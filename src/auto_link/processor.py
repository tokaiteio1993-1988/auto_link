"""HTML file discovery, parsing, concurrent checking, and safe cleaning.

Processing happens in three phases so that a whole site is checked with full
parallelism while memory stays bounded:

1. ``parse_html_document`` / ``collect_check_keys``: read each file and collect the
   unique links it references (the parsed tree is then discarded).
2. ``check_links``: check every unique link of every file at once on one executor.
3. ``finalize_document``: re-parse each file, build its report from the results of
   phase 2, and clean it (interactively or via ``--unwrap`` / ``--decompose``).

``process_html_file`` runs the three phases for a single file.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag

from .checker import IGNORED_SCHEMES, CheckResult, LinkChecker, resolve_with_base
from .console import BLUE, BOLD, CYAN, GREEN, RED, RESET, WHITE, YELLOW
from .i18n import t

TAG_ATTRS_DEFAULT: Tuple[Tuple[str, str], ...] = (("a", "href"),)
TAG_ATTRS_ALL: Tuple[Tuple[str, str], ...] = (
    ("a", "href"),
    ("img", "src"),
    ("img", "srcset"),
    ("link", "href"),
    ("script", "src"),
    ("iframe", "src"),
    ("source", "src"),
    ("source", "srcset"),
    ("audio", "src"),
    ("video", "src"),
    ("video", "poster"),
    ("track", "src"),
    ("embed", "src"),
    ("object", "data"),
)
VOID_OR_ASSET_TAGS = frozenset(
    {"img", "link", "script", "iframe", "source", "audio", "video", "track", "embed"}
)
# Attributes holding a comma-separated list of image candidates ("a.png 1x, b.png 2x").
MULTI_URL_ATTRS = frozenset({"srcset"})
# Optional attributes: a broken value is removed from the tag, but the element is kept.
SECONDARY_ATTRS = frozenset({"srcset", "poster"})
BACKUP_SUFFIX = ".bak"

ERROR_READ = "read"
ERROR_WRITE = "write"

# (raw url, directory of the HTML file, <base href>) -> identifies one link check.
CheckKey = Tuple[str, str, Optional[str]]
Occurrence = Tuple[Tag, str]


@dataclass
class LinkRecord:
    """Detailed audit entry for a single link occurrence."""

    file: str
    tag: str
    attr: str
    url: str
    resolved_url: str
    status: str
    reason: str


@dataclass
class FileReport:
    """Summary and records for a processed HTML file."""

    file: str
    total: int = 0
    broken: int = 0
    warnings: int = 0
    working: int = 0
    ignored: int = 0
    error: bool = False
    error_kind: Optional[str] = None  # "read" | "write" when error is True
    records: List[LinkRecord] = field(default_factory=list)

    def mark_error(self, kind: str) -> None:
        self.error = True
        # A write failure is more serious than a read failure: keep the worst one.
        if self.error_kind != ERROR_WRITE:
            self.error_kind = kind


@dataclass
class ParsedDocument:
    """A parsed HTML file and the links found in it, grouped by raw URL."""

    file: str
    soup: BeautifulSoup
    encoding: str
    file_dir: str
    base_href: Optional[str]
    occurrences: Dict[str, List[Occurrence]]
    resolved: Dict[str, str]
    skipped_local: int = 0
    total_refs: int = 0

    def check_keys(self) -> List[CheckKey]:
        return [(url, self.file_dir, self.base_href) for url in self.occurrences]


# --------------------------------------------------------------------------- #
# Reading & discovery
# --------------------------------------------------------------------------- #

def read_html_with_encoding(html_file: str) -> Tuple[str, str]:
    """Read an HTML file preserving its encoding (including UTF-8 BOM) without dropping bytes."""
    with open(html_file, "rb") as f:
        raw_bytes = f.read()

    has_utf8_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
    try:
        return raw_bytes.decode("utf-8-sig"), ("utf-8-sig" if has_utf8_bom else "utf-8")
    except UnicodeDecodeError:
        pass

    head_sample = raw_bytes[:4096].decode("ascii", errors="ignore")
    match = re.search(r'charset=["\']?\s*([a-zA-Z0-9._-]+)', head_sample, re.IGNORECASE)
    if match:
        declared = match.group(1).strip()
        try:
            return raw_bytes.decode(declared), declared
        except (LookupError, UnicodeDecodeError):
            pass

    for fallback in ("cp1252", "latin-1"):
        try:
            return raw_bytes.decode(fallback), fallback
        except UnicodeDecodeError:
            continue

    return raw_bytes.decode("utf-8", errors="replace"), "utf-8"


def collect_html_files(target_path: str, recursive: bool = False) -> List[str]:
    """Scan target_path and return a sorted list of absolute HTML file paths."""
    if os.path.isfile(target_path):
        if not target_path.lower().endswith((".html", ".htm")):
            print(
                f"{RED}{t('proc.not_html', path=target_path)}{RESET}"
            )
            return []
        return [os.path.abspath(target_path)]

    if os.path.isdir(target_path):
        matched_files: List[str] = []
        try:
            if recursive:
                def _walk_error(exc: OSError) -> None:
                    print(f"{YELLOW}{t('proc.walk_error', error=exc)}{RESET}")

                for root, _, files in os.walk(target_path, onerror=_walk_error):
                    for filename in files:
                        lower = filename.lower()
                        if lower.endswith((".html", ".htm")) and not lower.startswith("cleaned_"):
                            matched_files.append(os.path.abspath(os.path.join(root, filename)))
            else:
                for item in os.listdir(target_path):
                    full_path = os.path.join(target_path, item)
                    lower = item.lower()
                    if (
                        os.path.isfile(full_path)
                        and lower.endswith((".html", ".htm"))
                        and not lower.startswith("cleaned_")
                    ):
                        matched_files.append(os.path.abspath(full_path))
        except OSError as exc:
            print(f"{RED}{t('proc.walk_error', error=exc)}{RESET}")
            return []

        matched_files.sort()
        return matched_files

    print(f"{RED}{t('proc.not_found', path=target_path)}{RESET}")
    return []


def extract_base_href(soup: BeautifulSoup) -> Optional[str]:
    """Return the document's <base href="..."> value if present."""
    base_tag = soup.find("base", href=True)
    if base_tag and isinstance(base_tag, Tag):
        href = base_tag.get("href")
        if isinstance(href, str) and href.strip():
            return href.strip()
    return None


# --------------------------------------------------------------------------- #
# srcset helpers
# --------------------------------------------------------------------------- #

def parse_srcset(value: str) -> List[Tuple[str, str]]:
    """
    Split a srcset attribute into (url, descriptor) pairs, following the HTML spec:
    a URL is a run of non-whitespace characters (so data: URLs with commas survive);
    trailing commas end a candidate without descriptors.
    """
    candidates: List[Tuple[str, str]] = []
    i, n = 0, len(value)
    while i < n:
        while i < n and (value[i].isspace() or value[i] == ","):
            i += 1
        if i >= n:
            break
        start = i
        while i < n and not value[i].isspace():
            i += 1
        url = value[start:i]
        descriptor = ""
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            desc_start = i
            while i < n and value[i] != ",":
                i += 1
            descriptor = value[desc_start:i].strip()
        if url:
            candidates.append((url, descriptor))
    return candidates


def build_srcset(candidates: Sequence[Tuple[str, str]]) -> str:
    return ", ".join(f"{url} {desc}".strip() for url, desc in candidates)


def _attr_urls(attr: str, raw_value: str) -> List[str]:
    if attr in MULTI_URL_ATTRS:
        return [url for url, _ in parse_srcset(raw_value)]
    return [raw_value.strip()]


# --------------------------------------------------------------------------- #
# Phase 1: parse
# --------------------------------------------------------------------------- #

def parse_html_document(
    html_file: str,
    checker: LinkChecker,
    all_tags: bool = False,
) -> ParsedDocument:
    """Read and parse an HTML file and collect the links to check. Raises OSError/ValueError on failure."""
    html_content, file_encoding = read_html_with_encoding(html_file)
    soup = BeautifulSoup(html_content, "html.parser")

    file_dir = os.path.dirname(os.path.abspath(html_file)) or "."
    base_href = extract_base_href(soup)
    tag_specs = TAG_ATTRS_ALL if all_tags else TAG_ATTRS_DEFAULT

    doc = ParsedDocument(
        file=html_file,
        soup=soup,
        encoding=file_encoding,
        file_dir=file_dir,
        base_href=base_href,
        occurrences={},
        resolved={},
    )

    for tag_name, attr_name in tag_specs:
        for element in soup.find_all(tag_name, attrs={attr_name: True}):
            if not isinstance(element, Tag):
                continue
            raw_val = element.get(attr_name)
            if not isinstance(raw_val, str):
                continue

            for url in _attr_urls(attr_name, raw_val):
                if not url or url.startswith("#"):
                    continue

                resolved = resolve_with_base(url, base_href=base_href)
                scheme = urlparse(resolved).scheme.lower()

                if scheme in IGNORED_SCHEMES:
                    continue

                if scheme not in ("http", "https") and not checker.check_local:
                    doc.skipped_local += 1
                    continue

                doc.occurrences.setdefault(url, []).append((element, attr_name))
                doc.resolved[url] = resolved
                doc.total_refs += 1

    return doc


# --------------------------------------------------------------------------- #
# Phase 2: check
# --------------------------------------------------------------------------- #

def _print_result(progress: str, url: str, count_note: str, result: CheckResult) -> None:
    colors = {"ok": GREEN, "warning": YELLOW, "ignored": CYAN}
    color = colors.get(result.status, RED)
    label = t(f"status.{result.status}") if result.status in ("ok", "warning", "ignored") else t("status.broken")
    print(f"{progress} {WHITE}{url}{RESET}{count_note} -> {color}{label} ({result.reason}){RESET}")


def check_links(
    keys: Iterable[CheckKey],
    checker: LinkChecker,
    executor: Optional[ThreadPoolExecutor] = None,
    workers: int = 10,
    only_broken: bool = False,
    quiet: bool = False,
    occurrence_counts: Optional[Dict[CheckKey, int]] = None,
) -> Dict[CheckKey, CheckResult]:
    """Check all unique keys concurrently, printing progress, and return their results."""
    unique_keys = list(dict.fromkeys(keys))
    results: Dict[CheckKey, CheckResult] = {}
    if not unique_keys:
        return results

    def check_task(key: CheckKey) -> Tuple[CheckKey, CheckResult]:
        url, base_dir, base_href = key
        try:
            return key, checker.check_url(url, base_dir=base_dir, base_href=base_href)
        except Exception as exc:  # never let one malformed link abort the whole run
            return key, CheckResult("broken", t("reason.check_crashed", exc=type(exc).__name__))

    def run(pool: ThreadPoolExecutor) -> None:
        futures: List[Future] = [pool.submit(check_task, key) for key in unique_keys]
        total = len(futures)
        try:
            for done, future in enumerate(as_completed(futures), start=1):
                key, result = future.result()
                results[key] = result

                if quiet or (only_broken and result.status not in ("broken", "warning")):
                    continue
                count = (occurrence_counts or {}).get(key, 1)
                count_note = f" (x{count})" if count > 1 else ""
                _print_result(f"[{done}/{total}]", key[0], count_note, result)
        except BaseException:
            # Ctrl+C or an unexpected failure: drop queued checks so we exit quickly.
            for future in futures:
                future.cancel()
            raise

    if executor is not None:
        run(executor)
    else:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as local_executor:
            run(local_executor)
    return results


# --------------------------------------------------------------------------- #
# Phase 3: report & clean
# --------------------------------------------------------------------------- #

def _resolve_output_path(
    html_file: str,
    custom_output: Optional[str],
    in_place: bool,
    source_root: Optional[str] = None,
) -> str:
    """Compute output file path safely, preserving subdirectory structure for multi-file runs."""
    if custom_output:
        if source_root:
            rel_path = os.path.relpath(html_file, source_root)
            output_file = os.path.join(custom_output, rel_path)
        elif os.path.isdir(custom_output) or custom_output.endswith(("/", "\\")):
            output_file = os.path.join(custom_output, os.path.basename(html_file))
        else:
            output_file = custom_output

        parent_dir = os.path.dirname(output_file)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        return output_file

    if in_place:
        return html_file

    dir_name = os.path.dirname(html_file)
    base_name = "cleaned_" + os.path.basename(html_file)
    return os.path.join(dir_name, base_name) if dir_name else base_name


def next_backup_path(html_file: str) -> str:
    """
    Return a backup path that does not exist yet, so earlier backups are never overwritten:
    page.html.bak, then page.html.bak.1, page.html.bak.2, ...
    The first .bak therefore always holds the original, untouched file.
    """
    candidate = html_file + BACKUP_SUFFIX
    index = 1
    while os.path.exists(candidate):
        candidate = f"{html_file}{BACKUP_SUFFIX}.{index}"
        index += 1
    return candidate


def _atomic_write_text(path: str, text: str, encoding: str, mode_source: Optional[str] = None) -> None:
    """
    Write text to path atomically: write a temp file in the same folder, then replace.
    A crash, full disk, or encoding error never leaves a half-written HTML file behind.
    Characters the file's encoding cannot represent are written as HTML character
    references (&#8364;) instead of being silently replaced with '?'.
    newline="" keeps the document's original line endings on every platform.
    """
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp_path = tempfile.mkstemp(prefix=".auto_link_", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding=encoding, errors="xmlcharrefreplace", newline="") as f:
            f.write(text)
        # mkstemp creates private (0600) files: copy the permissions of the target or source.
        for candidate in (path, mode_source):
            if candidate and os.path.exists(candidate):
                try:
                    shutil.copymode(candidate, tmp_path)
                except OSError:
                    pass
                break
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def _copy_unchanged_to_output(
    html_file: str,
    custom_output: Optional[str],
    source_root: Optional[str],
    quiet: bool,
    report: FileReport,
) -> None:
    """When -o/--output is used, copy unmodified HTML files byte-for-byte so the output tree is complete."""
    if not custom_output:
        return
    try:
        output_file = _resolve_output_path(
            html_file=html_file,
            custom_output=custom_output,
            in_place=False,
            source_root=source_root,
        )
        if os.path.abspath(output_file) != os.path.abspath(html_file):
            shutil.copy2(html_file, output_file)
            if not quiet:
                print(f"{CYAN}{t('proc.copied', path=output_file)}{RESET}")
    except Exception as exc:
        print(f"{RED}{t('proc.copy_error', error=exc)}{RESET}")
        report.mark_error(ERROR_WRITE)


def _is_detached(tag: Tag) -> bool:
    """True if the tag (or one of its ancestors) was already removed from the document."""
    return bool(getattr(tag, "decomposed", False)) or tag.parent is None


def _remove_srcset_candidate(tag: Tag, attr: str, url: str, replacement: Optional[str] = None) -> None:
    """Drop (or replace) one URL inside a srcset; drop the attribute when nothing is left."""
    raw = tag.get(attr)
    candidates = parse_srcset(raw if isinstance(raw, str) else "")
    if replacement is None:
        kept = [(u, d) for u, d in candidates if u != url]
    else:
        kept = [(replacement if u == url else u, d) for u, d in candidates]

    if kept:
        tag[attr] = build_srcset(kept)
        return
    del tag[attr]
    # A <picture><source> without srcset or src is useless: remove it entirely.
    if tag.name == "source" and not tag.get("src"):
        tag.decompose()


def _clean_occurrence(tag: Tag, attr: str, url: str, mode: str) -> bool:
    """
    Remove one broken reference. mode is "unwrap" or "decompose".
    - srcset / poster: only the broken value is removed; the element is kept.
    - <a> (and <object>) on unwrap: the tag is removed, its content kept.
    - asset tags on unwrap, and any tag on decompose: the whole tag is removed.
    Returns True if something was changed.
    """
    if _is_detached(tag):
        return False
    if attr in MULTI_URL_ATTRS:
        _remove_srcset_candidate(tag, attr, url)
        return True
    if attr in SECONDARY_ATTRS:
        if tag.has_attr(attr):
            del tag[attr]
            return True
        return False
    if mode == "decompose" or tag.name in VOID_OR_ASSET_TAGS:
        tag.decompose()
    else:
        tag.unwrap()
    return True


def _unwrap_tag(tag: Tag) -> bool:
    """Unwrap an <a> tag (keeping anchor text) or safely remove a broken void/asset tag."""
    if _is_detached(tag):
        return False
    if tag.name in VOID_OR_ASSET_TAGS:
        tag.decompose()
    else:
        tag.unwrap()
    return True


def _replace_occurrence(tag: Tag, attr: str, url: str, new_url: str) -> None:
    if _is_detached(tag):
        return
    if attr in MULTI_URL_ATTRS:
        _remove_srcset_candidate(tag, attr, url, replacement=new_url)
    else:
        tag[attr] = new_url


def _print_header(html_file: str) -> None:
    print(f"\n{BOLD}{CYAN}{'=' * 60}{RESET}")
    print(f"{BOLD}{t('proc.analyzing')}{WHITE}{html_file}{RESET}")
    print(f"{BOLD}{CYAN}{'=' * 60}{RESET}")


def _print_link_totals(doc: ParsedDocument) -> None:
    if doc.base_href:
        print(f"{t('proc.base_href')}{WHITE}{doc.base_href}{RESET}")
    print(t("proc.total_links", total=f"{WHITE}{doc.total_refs}{RESET}", unique=len(doc.occurrences)))
    if doc.skipped_local:
        print(t("proc.skipped_local", count=f"{WHITE}{doc.skipped_local}{RESET}"))


def finalize_document(
    doc: ParsedDocument,
    results: Dict[CheckKey, CheckResult],
    checker: LinkChecker,
    auto_action: Optional[str] = None,
    in_place: bool = False,
    custom_output: Optional[str] = None,
    source_root: Optional[str] = None,
    quiet: bool = False,
    list_issues: bool = False,
) -> FileReport:
    """Build the report for a parsed document from check results, then clean and save it."""
    html_file = doc.file
    report = FileReport(file=html_file, total=doc.total_refs)

    if not doc.occurrences:
        if not quiet:
            print(f"{GREEN}{t('proc.no_links')}{RESET}")
        if auto_action != "check":
            _copy_unchanged_to_output(html_file, custom_output, source_root, quiet, report)
        return report

    broken_entries: List[Tuple[Tag, str, str]] = []  # (tag, attr, url)
    broken_by_url: List[Tuple[str, str, List[Occurrence]]] = []
    issues: List[Tuple[str, CheckResult]] = []

    for url, occurrences in doc.occurrences.items():
        key: CheckKey = (url, doc.file_dir, doc.base_href)
        result = results.get(key)
        if result is None:  # not checked in phase 2 (e.g. file changed meanwhile)
            result = checker.check_url(url, base_dir=doc.file_dir, base_href=doc.base_href)
        resolved = doc.resolved[url]

        for tag, attr in occurrences:
            report.records.append(
                LinkRecord(
                    file=html_file,
                    tag=tag.name,
                    attr=attr,
                    url=url,
                    resolved_url=resolved,
                    status=result.status,
                    reason=result.reason,
                )
            )

        if result.status == "broken":
            report.broken += len(occurrences)
            broken_by_url.append((url, result.reason, occurrences))
            for tag, attr in occurrences:
                broken_entries.append((tag, attr, url))
            issues.append((url, result))
        elif result.status == "warning":
            report.warnings += len(occurrences)
            issues.append((url, result))
        elif result.status == "ignored":
            report.ignored += len(occurrences)
        else:
            report.working += len(occurrences)

    # Summary
    if not quiet:
        if list_issues and issues:
            print()
            for url, result in issues:
                _print_result(" -", url, "", result)
        print(f"\n{BOLD}{t('proc.summary', name=os.path.basename(html_file))}{RESET}")
        print(f"{t('proc.sum_broken')}{RED if report.broken else GREEN}{report.broken}{RESET}")
        if report.warnings:
            print(f"{t('proc.sum_warnings')}{YELLOW}{report.warnings}{RESET}")
        if report.ignored:
            print(f"{t('proc.sum_ignored')}{CYAN}{report.ignored}{RESET}")
        print(f"{t('proc.sum_working')}{GREEN}{report.working}{RESET}")
    elif report.broken:
        print(f"{RED}{t('proc.quiet_broken', path=html_file, count=report.broken)}{RESET}")

    if not broken_entries:
        if not quiet:
            print(f"{GREEN}{t('proc.no_broken')}{RESET}")
        if auto_action != "check":
            _copy_unchanged_to_output(html_file, custom_output, source_root, quiet, report)
        return report

    if auto_action == "check":
        if not quiet:
            print(f"{YELLOW}{t('proc.check_only')}{RESET}")
        return report

    # Handle cleaning action (interactive menu or CLI flag)
    choice = auto_action
    if not choice:
        if not sys.stdin.isatty():
            if not quiet:
                print(f"{YELLOW}{t('proc.non_interactive')}{RESET}")
            _copy_unchanged_to_output(html_file, custom_output, source_root, quiet, report)
            return report

        print(t("proc.menu_title"))
        print(t("proc.menu_1"))
        print(t("proc.menu_2"))
        print(t("proc.menu_3"))
        print(t("proc.menu_n"))

        try:
            choice = input(t("proc.menu_prompt")).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print(t("proc.interrupted"))
            _copy_unchanged_to_output(html_file, custom_output, source_root, quiet, report)
            return report

    if choice in ("1", "unwrap", "yes", "y"):
        unwrapped = sum(1 for tag, attr, url in broken_entries if _clean_occurrence(tag, attr, url, "unwrap"))
        if not quiet:
            print(f"{GREEN}{t('proc.unwrapped', count=unwrapped)}{RESET}")

    elif choice in ("2", "decompose"):
        removed = sum(1 for tag, attr, url in broken_entries if _clean_occurrence(tag, attr, url, "decompose"))
        if not quiet:
            print(f"{YELLOW}{t('proc.removed', count=removed)}{RESET}")

    elif choice in ("3", "replace"):
        for url, reason, occurrences in broken_by_url:
            count_note = t("proc.occurrences", count=len(occurrences)) if len(occurrences) > 1 else ""
            print(t("proc.broken_link", url=f"{RED}{url}{RESET}", reason=reason, note=count_note))
            try:
                new_url = input(t("proc.replace_prompt")).strip()
            except (EOFError, KeyboardInterrupt):
                print(t("proc.replace_interrupted"))
                break

            if new_url.lower() == "s":
                print(f"{CYAN}{t('proc.skipped')}{RESET}")
            elif new_url:
                for tag, attr in occurrences:
                    _replace_occurrence(tag, attr, url, new_url)
                print(f"{GREEN}{t('proc.replaced', count=len(occurrences), url=new_url)}{RESET}")
            else:
                for tag, attr in occurrences:
                    _clean_occurrence(tag, attr, url, "unwrap")
                print(f"{YELLOW}{t('proc.unwrapped_n', count=len(occurrences))}{RESET}")
    else:
        if not quiet:
            print(t("proc.no_changes"))
        _copy_unchanged_to_output(html_file, custom_output, source_root, quiet, report)
        return report

    # Save output file safely
    try:
        output_file = _resolve_output_path(
            html_file=html_file,
            custom_output=custom_output,
            in_place=in_place,
            source_root=source_root,
        )
    except OSError as exc:
        print(f"{RED}{t('proc.output_error', error=exc)}{RESET}")
        report.mark_error(ERROR_WRITE)
        return report

    if in_place:
        backup_file = next_backup_path(html_file)
        try:
            shutil.copy2(html_file, backup_file)
            if not quiet:
                print(f"{CYAN}{t('proc.backup', path=backup_file)}{RESET}")
        except Exception as exc:
            print(f"{RED}{t('proc.backup_fail', error=exc)}{RESET}")
            report.mark_error(ERROR_WRITE)
            return report

    try:
        _atomic_write_text(output_file, str(doc.soup), doc.encoding, mode_source=html_file)
        if not quiet:
            print(f"{GREEN}{t('proc.saved', path=output_file)}{RESET}")
    except Exception as exc:
        print(f"{RED}{t('proc.write_error', error=exc)}{RESET}")
        report.mark_error(ERROR_WRITE)

    return report


def _occurrence_counts(doc: ParsedDocument) -> Dict[CheckKey, int]:
    return {(url, doc.file_dir, doc.base_href): len(occ) for url, occ in doc.occurrences.items()}


def process_html_file(
    html_file: str,
    checker: LinkChecker,
    workers: int = 10,
    auto_action: Optional[str] = None,
    in_place: bool = False,
    custom_output: Optional[str] = None,
    source_root: Optional[str] = None,
    all_tags: bool = False,
    only_broken: bool = False,
    quiet: bool = False,
    executor: Optional[ThreadPoolExecutor] = None,
) -> FileReport:
    """Analyze links within one HTML file and perform optional interactive or automated cleaning."""
    if not quiet:
        _print_header(html_file)

    try:
        doc = parse_html_document(html_file, checker, all_tags=all_tags)
    except Exception as exc:
        print(f"{RED}{t('proc.read_error', path=html_file, error=exc)}{RESET}")
        report = FileReport(file=html_file)
        report.mark_error(ERROR_READ)
        return report

    if not quiet:
        _print_link_totals(doc)

    results: Dict[CheckKey, CheckResult] = {}
    if doc.occurrences:
        if not quiet:
            print(f"\n{BLUE}{t('proc.checking', count=len(doc.occurrences), workers=workers)}{RESET}\n")
        results = check_links(
            doc.check_keys(),
            checker,
            executor=executor,
            workers=workers,
            only_broken=only_broken,
            quiet=quiet,
            occurrence_counts=_occurrence_counts(doc),
        )

    return finalize_document(
        doc,
        results,
        checker,
        auto_action=auto_action,
        in_place=in_place,
        custom_output=custom_output,
        source_root=source_root,
        quiet=quiet,
    )


def process_html_files(
    html_files: Sequence[str],
    checker: LinkChecker,
    executor: Optional[ThreadPoolExecutor] = None,
    workers: int = 10,
    auto_action: Optional[str] = None,
    in_place: bool = False,
    custom_output: Optional[str] = None,
    source_root: Optional[str] = None,
    all_tags: bool = False,
    only_broken: bool = False,
    quiet: bool = False,
) -> List[FileReport]:
    """
    Process many files: collect the links of all files first, check them all at once
    (full parallelism even when each page has few links), then report and clean each file.
    """
    if len(html_files) == 1:
        return [
            process_html_file(
                html_files[0], checker, workers=workers, auto_action=auto_action, in_place=in_place,
                custom_output=custom_output, source_root=source_root, all_tags=all_tags,
                only_broken=only_broken, quiet=quiet, executor=executor,
            )
        ]

    # Phase 1: collect check keys; parsed trees are discarded to keep memory bounded.
    failed: Dict[str, FileReport] = {}
    keys: List[CheckKey] = []
    for html_file in html_files:
        try:
            keys.extend(parse_html_document(html_file, checker, all_tags=all_tags).check_keys())
        except Exception as exc:
            print(f"{RED}{t('proc.read_error', path=html_file, error=exc)}{RESET}")
            report = FileReport(file=html_file)
            report.mark_error(ERROR_READ)
            failed[html_file] = report

    # Phase 2: check every unique link of every file concurrently.
    unique_count = len(dict.fromkeys(keys))
    if unique_count and not quiet:
        print(
            f"\n{BLUE}{t('proc.checking_all', count=unique_count, files=len(html_files), workers=workers)}{RESET}\n"
        )
    results = check_links(
        keys, checker, executor=executor, workers=workers, only_broken=only_broken, quiet=quiet
    )

    # Phase 3: per-file report and cleaning (re-parse so edits start from a fresh tree).
    reports: List[FileReport] = []
    for html_file in html_files:
        if html_file in failed:
            reports.append(failed[html_file])
            continue
        if not quiet:
            _print_header(html_file)
        try:
            doc = parse_html_document(html_file, checker, all_tags=all_tags)
        except Exception as exc:
            print(f"{RED}{t('proc.read_error', path=html_file, error=exc)}{RESET}")
            report = FileReport(file=html_file)
            report.mark_error(ERROR_READ)
            reports.append(report)
            continue
        if not quiet:
            _print_link_totals(doc)
        reports.append(
            finalize_document(
                doc,
                results,
                checker,
                auto_action=auto_action,
                in_place=in_place,
                custom_output=custom_output,
                source_root=source_root,
                quiet=quiet,
                list_issues=True,
            )
        )
    return reports
