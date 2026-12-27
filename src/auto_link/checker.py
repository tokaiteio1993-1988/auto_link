"""Thread-safe link verification engine with retries, caching, and exclusions."""

from __future__ import annotations

import os
import queue
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Dict, Iterator, List, Optional, Pattern, Sequence, Tuple
from urllib.parse import unquote, urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter

from .i18n import t

IGNORED_SCHEMES = frozenset({
    "javascript", "mailto", "tel", "sms", "data", "blob",
    "ftp", "ftps", "file", "about", "whatsapp", "skype", "irc", "magnet",
})

DEFAULT_HEADERS: Dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


@dataclass(frozen=True)
class CheckResult:
    """Outcome of checking a single URL or local file path."""

    status: str  # "ok" | "broken" | "warning" | "ignored"
    reason: str


def normalize_url(url: str) -> str:
    """Normalize protocol-relative URLs (//example.com) to https://."""
    if url.startswith("//"):
        return f"https:{url}"
    return url


def resolve_with_base(url: str, base_href: Optional[str] = None) -> str:
    """
    Resolve a URL against an HTML <base href="..."> if present.
    - Absolute URLs (http/https/protocol-relative) are normalized directly.
    - Relative URLs with an http/https <base href> are resolved via urljoin.
    """
    normalized = normalize_url(url)
    parsed = urlparse(normalized)
    if parsed.scheme.lower() in ("http", "https"):
        return normalized

    if base_href:
        norm_base = normalize_url(base_href.strip())
        base_parsed = urlparse(norm_base)
        if base_parsed.scheme.lower() in ("http", "https"):
            return urljoin(norm_base, url)

    return normalized


class LinkChecker:
    """Manages thread-safe link verification, per-host throttling, exclusions, and caching."""

    def __init__(
        self,
        timeout: int = 8,
        check_local: bool = False,
        base_dir: str = ".",
        site_root: Optional[str] = None,
        workers: int = 10,
        retries: int = 2,
        ignore_patterns: Optional[Sequence[str]] = None,
        exclude_domains: Optional[Sequence[str]] = None,
        max_per_host: int = 4,
    ) -> None:
        self.timeout = timeout
        self.check_local = check_local
        self.base_dir = os.path.abspath(base_dir)
        self.site_root = os.path.abspath(site_root) if site_root else self.base_dir
        self.workers = max(1, workers)
        self.retries = max(0, retries)
        self.max_per_host = max(1, max_per_host)

        self.ignore_patterns: List[Pattern[str]] = [
            re.compile(pattern) for pattern in (ignore_patterns or [])
        ]
        self.exclude_domains: Tuple[str, ...] = tuple(
            d.strip().lower().lstrip(".") for d in (exclude_domains or []) if d.strip()
        )

        self.cache: Dict[Tuple[str, str], CheckResult] = {}
        self.lock = threading.Lock()
        # Keys currently being checked by some thread: other threads asking for the
        # same key wait for that result instead of sending a duplicate request.
        self._inflight: Dict[Tuple[str, str], threading.Event] = {}
        self._host_semaphores: Dict[str, threading.BoundedSemaphore] = {}
        self._session_pool: "queue.LifoQueue[requests.Session]" = queue.LifoQueue()

    def __enter__(self) -> "LinkChecker":
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.close()

    def close(self) -> None:
        """Close all pooled HTTP sessions."""
        while True:
            try:
                sess = self._session_pool.get_nowait()
            except queue.Empty:
                break
            try:
                sess.close()
            except Exception:
                pass

    def _create_session(self) -> requests.Session:
        session = requests.Session()
        session.headers.update(DEFAULT_HEADERS)
        pool_size = max(10, self.workers)
        adapter = HTTPAdapter(pool_connections=pool_size, pool_maxsize=pool_size)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        return session

    @contextmanager
    def _borrow_session(self) -> Iterator[requests.Session]:
        """Borrow a reusable HTTP session from the bounded pool (prevents session leaks across pools)."""
        try:
            session = self._session_pool.get_nowait()
        except queue.Empty:
            session = self._create_session()
        try:
            yield session
        finally:
            self._session_pool.put(session)

    def _get_host_semaphore(self, host: str) -> threading.BoundedSemaphore:
        """Limit simultaneous requests to the same hostname to avoid rate-limiting."""
        with self.lock:
            sem = self._host_semaphores.get(host)
            if sem is None:
                sem = threading.BoundedSemaphore(self.max_per_host)
                self._host_semaphores[host] = sem
            return sem

    def is_ignored(self, url: str, resolved_url: Optional[str] = None) -> Optional[str]:
        """Return an ignore reason if the URL matches any regex or excluded domain."""
        candidates = [url]
        if resolved_url and resolved_url != url:
            candidates.append(resolved_url)

        for pattern in self.ignore_patterns:
            for candidate in candidates:
                if pattern.search(candidate):
                    return t("reason.ignored_pattern", pattern=pattern.pattern)

        if self.exclude_domains:
            target = resolved_url or normalize_url(url)
            hostname = (urlparse(target).hostname or "").lower()
            if hostname:
                for domain in self.exclude_domains:
                    if hostname == domain or hostname.endswith("." + domain):
                        return t("reason.excluded_domain", domain=domain)

        return None

    def resolve_local_path(
        self,
        url: str,
        base_dir: Optional[str] = None,
        base_href: Optional[str] = None,
    ) -> str:
        """
        Resolve a local/relative href to an absolute filesystem path.
        Handles query strings, fragments, URL percent-encoding, local <base href>, and root-relative paths.
        """
        clean_path = url.split("?", 1)[0].split("#", 1)[0]
        decoded_path = unquote(clean_path)
        anchor_dir = os.path.abspath(base_dir) if base_dir else self.base_dir

        if base_href:
            clean_base = unquote(base_href.strip().split("?", 1)[0].split("#", 1)[0])
            if clean_base and not urlparse(normalize_url(clean_base)).scheme:
                if clean_base.startswith("/"):
                    anchor_dir = os.path.normpath(
                        os.path.abspath(os.path.join(self.site_root, clean_base.lstrip("/")))
                    )
                else:
                    anchor_dir = os.path.normpath(
                        os.path.abspath(os.path.join(anchor_dir, clean_base))
                    )
                if not clean_base.endswith("/") and os.path.isfile(anchor_dir):
                    anchor_dir = os.path.dirname(anchor_dir)

        if not decoded_path:
            return anchor_dir

        if decoded_path.startswith("/"):
            rel = decoded_path.lstrip("/")
            return os.path.normpath(os.path.abspath(os.path.join(self.site_root, rel)))

        return os.path.normpath(os.path.abspath(os.path.join(anchor_dir, decoded_path)))

    def _check_remote_once(
        self, session: requests.Session, url: str
    ) -> Tuple[int, Optional[str]]:
        """Execute a single HEAD (with streamed GET fallback) check for a remote URL."""
        status_code: Optional[int] = None
        retry_after: Optional[str] = None

        try:
            with session.head(url, allow_redirects=True, timeout=self.timeout) as resp:
                status_code = resp.status_code
                retry_after = resp.headers.get("Retry-After")
        except (requests.exceptions.ConnectionError, requests.exceptions.ChunkedEncodingError):
            status_code = None

        if (
            status_code is None
            or status_code in (400, 403, 404, 405, 429)
            or status_code >= 500
        ):
            with session.get(
                url, allow_redirects=True, timeout=self.timeout, stream=True
            ) as resp:
                status_code = resp.status_code
                retry_after = resp.headers.get("Retry-After")

        return status_code, retry_after

    @staticmethod
    def _parse_retry_delay(retry_after: Optional[str], attempt: int) -> float:
        """Compute bounded backoff delay in seconds."""
        if retry_after:
            try:
                delay = float(retry_after)
                if delay >= 0:
                    return min(delay, 10.0)
            except ValueError:
                pass
        return min(1.0 * (2 ** attempt), 8.0)

    def _get_or_compute(
        self, cache_key: Tuple[str, str], compute: Callable[[], CheckResult]
    ) -> CheckResult:
        """
        Return the cached result for cache_key, or compute it exactly once.
        Concurrent callers asking for a key that is already being checked wait for
        that check to finish instead of sending a duplicate request.
        """
        while True:
            with self.lock:
                cached = self.cache.get(cache_key)
                if cached is not None:
                    return CheckResult(cached.status, t("reason.cached", reason=cached.reason))
                event = self._inflight.get(cache_key)
                if event is None:
                    event = threading.Event()
                    self._inflight[cache_key] = event
                    break
            # Another thread owns this key: wait, then re-read the cache. If the owner
            # failed with an unexpected exception the cache stays empty and we retry.
            event.wait()

        try:
            result = compute()
            with self.lock:
                self.cache[cache_key] = result
            return result
        finally:
            with self.lock:
                self._inflight.pop(cache_key, None)
            event.set()

    def check_url(
        self,
        url: str,
        base_dir: Optional[str] = None,
        base_href: Optional[str] = None,
    ) -> CheckResult:
        """Test whether a single URL or local file link responds properly."""
        resolved = resolve_with_base(url, base_href=base_href)

        ignore_reason = self.is_ignored(url, resolved_url=resolved)
        if ignore_reason:
            return CheckResult("ignored", ignore_reason)

        parsed = urlparse(resolved)
        scheme = parsed.scheme.lower()

        # Step 1: Handle Local / Relative links
        if scheme not in ("http", "https"):
            if not self.check_local:
                return CheckResult("ok", t("reason.local_skipped"))

            target_path = self.resolve_local_path(url, base_dir=base_dir, base_href=base_href)

            def check_local_path() -> CheckResult:
                if os.path.exists(target_path):
                    return CheckResult("ok", t("reason.local_exists"))
                return CheckResult("broken", t("reason.local_missing", path=target_path))

            return self._get_or_compute(("local", target_path), check_local_path)

        # Step 2: Remote web links (cached and deduplicated across threads)
        return self._get_or_compute(
            ("remote", resolved), lambda: self._check_remote(resolved, parsed.hostname)
        )

    def _check_remote(self, resolved: str, hostname: Optional[str]) -> CheckResult:
        """Check a remote URL with per-host throttling and retries."""
        host = (hostname or "").lower()
        semaphore = self._get_host_semaphore(host) if host else None
        res = CheckResult("broken", t("reason.request_failed"))

        with self._borrow_session() as session:
            for attempt in range(self.retries + 1):
                try:
                    if semaphore is not None:
                        with semaphore:
                            status_code, retry_after = self._check_remote_once(session, resolved)
                    else:
                        status_code, retry_after = self._check_remote_once(session, resolved)

                    if status_code < 400:
                        res = CheckResult("ok", f"HTTP {status_code}")
                        break

                    if status_code == 429:
                        if attempt < self.retries:
                            time.sleep(self._parse_retry_delay(retry_after, attempt))
                            continue
                        res = CheckResult("warning", t("reason.rate_limited"))
                        break

                    if status_code in (502, 503, 504) and attempt < self.retries:
                        time.sleep(self._parse_retry_delay(retry_after, attempt))
                        continue

                    res = CheckResult("broken", f"HTTP {status_code}")
                    break

                except requests.exceptions.Timeout:
                    if attempt < self.retries:
                        time.sleep(self._parse_retry_delay(None, attempt))
                        continue
                    res = CheckResult("broken", t("reason.timeout", seconds=self.timeout))
                except requests.exceptions.TooManyRedirects:
                    res = CheckResult("broken", t("reason.redirects"))
                    break
                except requests.exceptions.SSLError:
                    res = CheckResult("broken", t("reason.ssl"))
                    break
                except requests.exceptions.ConnectionError:
                    if attempt < self.retries:
                        time.sleep(self._parse_retry_delay(None, attempt))
                        continue
                    res = CheckResult("broken", t("reason.connection"))
                except requests.exceptions.RequestException as exc:
                    res = CheckResult("broken", t("reason.request_failed_exc", exc=type(exc).__name__))
                    break
                except (ValueError, UnicodeError) as exc:
                    # Malformed URLs (bad IDNA host, invalid port, ...) that urllib3 rejects
                    # outside the requests exception hierarchy: report, never crash the run.
                    res = CheckResult("broken", t("reason.invalid_url", exc=type(exc).__name__))
                    break

        return res
