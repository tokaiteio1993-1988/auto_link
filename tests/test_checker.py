"""Unit tests for auto_link.checker."""

from __future__ import annotations

from pathlib import Path

from auto_link.checker import LinkChecker, normalize_url, resolve_with_base


def test_normalize_and_resolve_with_base() -> None:
    assert normalize_url("//cdn.example.com/app.js") == "https://cdn.example.com/app.js"
    assert normalize_url("https://example.com") == "https://example.com"
    assert (
        resolve_with_base("post.html", "https://example.com/blog/")
        == "https://example.com/blog/post.html"
    )
    assert (
        resolve_with_base("https://other.com/x", "https://example.com/blog/")
        == "https://other.com/x"
    )


def test_remote_status_fallback_retries_and_429(local_server) -> None:
    base = local_server.base_url
    with LinkChecker(timeout=5, retries=2) as checker:
        ok = checker.check_url(f"{base}/ok")
        assert ok.status == "ok" and "200" in ok.reason

        fallback = checker.check_url(f"{base}/head-blocked")
        assert fallback.status == "ok" and "200" in fallback.reason

        broken = checker.check_url(f"{base}/broken")
        assert broken.status == "broken" and "404" in broken.reason

        rate_limited = checker.check_url(f"{base}/rate-limited")
        assert rate_limited.status == "warning" and "429" in rate_limited.reason

        flaky = checker.check_url(f"{base}/flaky")
        assert flaky.status == "ok" and "200" in flaky.reason

        cached = checker.check_url(f"{base}/ok")
        assert cached.status == "ok" and "(cached)" in cached.reason


def test_local_cache_isolation_and_url_decoding(tmp_path: Path) -> None:
    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    dir_a.mkdir()
    dir_b.mkdir()

    (tmp_path / "shared.html").write_text("shared", encoding="utf-8")
    (dir_a / "about.html").write_text("about", encoding="utf-8")
    (dir_a / "my file.html").write_text("spaces", encoding="utf-8")

    with LinkChecker(check_local=True, base_dir=str(tmp_path), site_root=str(tmp_path)) as checker:
        assert checker.check_url("about.html", base_dir=str(dir_a)).status == "ok"
        assert checker.check_url("about.html", base_dir=str(dir_b)).status == "broken"
        assert checker.check_url("my%20file.html#sec?v=1", base_dir=str(dir_a)).status == "ok"
        assert checker.check_url("/shared.html", base_dir=str(dir_b)).status == "ok"


def test_ignore_patterns_and_exclude_domains() -> None:
    with LinkChecker(
        ignore_patterns=[r"localhost:\d+", r"/private/"],
        exclude_domains=["linkedin.com", ".example.org"],
    ) as checker:
        r1 = checker.check_url("https://www.linkedin.com/in/user")
        assert r1.status == "ignored" and "linkedin.com" in r1.reason

        r2 = checker.check_url("https://linkedin.com/company/x")
        assert r2.status == "ignored"

        r3 = checker.check_url("https://sub.example.org/page")
        assert r3.status == "ignored"

        r4 = checker.check_url("http://localhost:8080/health")
        assert r4.status == "ignored"

        r5 = checker.check_url("https://mysite.test/private/doc")
        assert r5.status == "ignored"
