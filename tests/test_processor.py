"""Unit tests for auto_link.processor."""

from __future__ import annotations

from pathlib import Path

from auto_link.checker import LinkChecker
from auto_link.processor import collect_html_files, process_html_file


def test_collect_html_files_recursive(tmp_path: Path) -> None:
    sub = tmp_path / "sub"
    sub.mkdir()
    (tmp_path / "index.html").write_text("", encoding="utf-8")
    (tmp_path / "cleaned_index.html").write_text("", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("", encoding="utf-8")
    (sub / "page.htm").write_text("", encoding="utf-8")
    (sub / "cleaned_page.htm").write_text("", encoding="utf-8")

    non_rec = collect_html_files(str(tmp_path), recursive=False)
    assert len(non_rec) == 1 and non_rec[0].endswith("index.html")

    rec = collect_html_files(str(tmp_path), recursive=True)
    assert len(rec) == 2
    assert all("cleaned_" not in p for p in rec)

    explicit = collect_html_files(str(tmp_path / "cleaned_index.html"))
    assert len(explicit) == 1


def test_dedup_429_protection_and_unwrap(tmp_path: Path, local_server) -> None:
    base = local_server.base_url
    html = tmp_path / "page.html"
    html.write_text(
        f'<a href="{base}/ok">OK</a>'
        f'<a href="{base}/broken">Broken</a>'
        f'<a href="{base}/rate-limited">RL</a>'
        + f'<a href="{base}/dup">Dup</a>' * 5
        + '<a href="data:text/plain;base64,SGVsbG8=">Data</a>',
        encoding="utf-8",
    )
    out = tmp_path / "cleaned.html"

    with LinkChecker(timeout=5, workers=5, retries=1) as checker:
        report = process_html_file(
            str(html), checker, workers=5, auto_action="unwrap", custom_output=str(out), quiet=True
        )

    assert report.broken == 1
    assert report.warnings == 1
    assert report.working == 6
    assert local_server.hits.get(("HEAD", "/dup"), 0) == 1

    cleaned = out.read_text(encoding="utf-8")
    assert f"{base}/broken" not in cleaned and "Broken" in cleaned
    assert f"{base}/rate-limited" in cleaned


def test_all_tags_and_base_href(tmp_path: Path, local_server) -> None:
    base = local_server.base_url
    html = tmp_path / "assets.html"
    html.write_text(
        f'<html><head><base href="{base}/blog/"></head>'
        f'<body>'
        f'<a href="post.html">Post</a>'
        f'<img src="{base}/img.png" alt="ok">'
        f'<img src="{base}/missing.png" alt="bad">'
        f'<script src="{base}/app.js"></script>'
        f'<script src="{base}/missing.js"></script>'
        f'</body></html>',
        encoding="utf-8",
    )
    out = tmp_path / "assets_clean.html"

    with LinkChecker(timeout=5, retries=0) as checker:
        report = process_html_file(
            str(html),
            checker,
            workers=4,
            auto_action="unwrap",
            custom_output=str(out),
            all_tags=True,
            quiet=True,
        )

    assert report.working == 3
    assert report.broken == 2
    cleaned = out.read_text(encoding="utf-8")
    assert "missing.png" not in cleaned
    assert "missing.js" not in cleaned
    assert "img.png" in cleaned
    assert "post.html" in cleaned


def test_encoding_preservation_and_exact_backup(tmp_path: Path, local_server) -> None:
    base = local_server.base_url
    html = tmp_path / "latin.html"
    original = (
        '<html><head><meta charset="windows-1252"></head>'
        f'<body><p>Naïve façade — £50 © 2026</p><a href="{base}/broken">Broken</a></body></html>'
    )
    original_bytes = original.encode("cp1252")
    html.write_bytes(original_bytes)

    with LinkChecker(timeout=5, retries=0) as checker:
        process_html_file(str(html), checker, workers=2, auto_action="unwrap", in_place=True, quiet=True)

    bak = tmp_path / "latin.html.bak"
    assert bak.read_bytes() == original_bytes

    cleaned = html.read_bytes().decode("cp1252")
    assert "Naïve façade — £50 © 2026" in cleaned
    assert "<a " not in cleaned and "Broken" in cleaned


def test_utf8_bom_preserved(tmp_path: Path, local_server) -> None:
    base = local_server.base_url
    html = tmp_path / "bom.html"
    html.write_bytes(f'\ufeff<a href="{base}/broken">Sample text</a>'.encode("utf-8"))

    with LinkChecker(timeout=5, retries=0) as checker:
        process_html_file(str(html), checker, workers=2, auto_action="unwrap", in_place=True, quiet=True)

    assert html.read_bytes().startswith(b"\xef\xbb\xbf")


def test_session_pool_bounded_across_many_calls(local_server) -> None:
    base = local_server.base_url
    with LinkChecker(timeout=5, workers=2, retries=0) as checker:
        for i in range(10):
            checker.cache.clear()
            checker.check_url(f"{base}/ok?n={i}")
        assert checker._session_pool.qsize() == 1


def test_recursive_output_copies_unchanged_and_cleaned_files(tmp_path: Path, local_server) -> None:
    base = local_server.base_url
    site = tmp_path / "site"
    dir_a = site / "a"
    dir_sub = site / "sub"
    dir_a.mkdir(parents=True)
    dir_sub.mkdir(parents=True)

    html_broken = dir_a / "index.html"
    html_ok = dir_sub / "ok.html"
    html_empty = dir_sub / "empty.html"

    html_broken.write_text(f'<a href="{base}/broken">Broken</a>', encoding="utf-8")
    ok_content = f'<p>Intact &nbsp; <a href="{base}/ok">OK</a></p>'
    html_ok.write_text(ok_content, encoding="utf-8")
    empty_content = "<p>No links here</p>"
    html_empty.write_text(empty_content, encoding="utf-8")

    out_dir = tmp_path / "out"
    with LinkChecker(timeout=5, retries=0, base_dir=str(site), site_root=str(site)) as checker:
        for f in (html_broken, html_ok, html_empty):
            process_html_file(
                str(f), checker, auto_action="unwrap", custom_output=str(out_dir), source_root=str(site), quiet=True
            )

    assert (out_dir / "a" / "index.html").read_text(encoding="utf-8") == "Broken"
    # Unchanged files must be copied byte-for-byte into the output directory
    assert (out_dir / "sub" / "ok.html").read_text(encoding="utf-8") == ok_content
    assert (out_dir / "sub" / "empty.html").read_text(encoding="utf-8") == empty_content


def test_output_copies_file_when_cleaning_skipped(tmp_path: Path, local_server, monkeypatch) -> None:
    base = local_server.base_url
    site = tmp_path / "site"
    site.mkdir()
    index = site / "index.html"
    original = f'<a href="{base}/broken">KeepMe</a>'
    index.write_text(original, encoding="utf-8")

    # 1. Non-interactive stdin without auto_action still copies untouched file to -o
    out_non_tty = tmp_path / "out_non_tty"
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with LinkChecker(timeout=5, retries=0, base_dir=str(site), site_root=str(site)) as checker:
        process_html_file(
            str(index), checker, auto_action=None, custom_output=str(out_non_tty), source_root=str(site), quiet=True
        )
    assert (out_non_tty / "index.html").read_text(encoding="utf-8") == original

    # 2. Interactive choice 'n' still copies untouched file to -o
    out_n = tmp_path / "out_n"
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "n")
    with LinkChecker(timeout=5, retries=0, base_dir=str(site), site_root=str(site)) as checker:
        process_html_file(
            str(index), checker, auto_action=None, custom_output=str(out_n), source_root=str(site), quiet=True
        )
    assert (out_n / "index.html").read_text(encoding="utf-8") == original

    # 3. Interactive Ctrl+C / KeyboardInterrupt still copies untouched file to -o
    out_ctrlc = tmp_path / "out_ctrlc"

    def _raise_kb(_: str) -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", _raise_kb)
    with LinkChecker(timeout=5, retries=0, base_dir=str(site), site_root=str(site)) as checker:
        process_html_file(
            str(index), checker, auto_action=None, custom_output=str(out_ctrlc), source_root=str(site), quiet=True
        )
    assert (out_ctrlc / "index.html").read_text(encoding="utf-8") == original
