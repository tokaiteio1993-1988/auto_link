"""Unit tests for auto_link.processor."""

from __future__ import annotations

from pathlib import Path

import threading

from auto_link.checker import LinkChecker
from auto_link.processor import (
    _atomic_write_text,
    build_srcset,
    collect_html_files,
    next_backup_path,
    parse_srcset,
    process_html_file,
    process_html_files,
)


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


def test_in_place_never_overwrites_previous_backup(tmp_path: Path, local_server) -> None:
    base = local_server.base_url
    html = tmp_path / "page.html"
    original = f'<a href="{base}/broken">First</a>'
    html.write_text(original, encoding="utf-8")

    with LinkChecker(timeout=5, retries=0) as checker:
        process_html_file(str(html), checker, auto_action="unwrap", in_place=True, quiet=True)

    second = f'<p>First</p><a href="{base}/missing">Second</a>'
    html.write_text(second, encoding="utf-8")
    with LinkChecker(timeout=5, retries=0) as checker:
        process_html_file(str(html), checker, auto_action="unwrap", in_place=True, quiet=True)

    # The first .bak still holds the untouched original; the second run got its own backup.
    assert (tmp_path / "page.html.bak").read_text(encoding="utf-8") == original
    assert (tmp_path / "page.html.bak.1").read_text(encoding="utf-8") == second
    assert next_backup_path(str(html)).endswith("page.html.bak.2")


def test_parse_and_build_srcset() -> None:
    value = "a.png 1x, b.png 2x,c.png, data:image/png;base64,AA,BB 3x , d.png 480w"
    assert parse_srcset(value) == [
        ("a.png", "1x"),
        ("b.png", "2x"),
        ("c.png", ""),
        ("data:image/png;base64,AA,BB", "3x"),
        ("d.png", "480w"),
    ]
    assert build_srcset([("a.png", "1x"), ("c.png", "")]) == "a.png 1x, c.png"
    assert parse_srcset("   ") == []


def test_srcset_poster_and_object_cleaning(tmp_path: Path, local_server) -> None:
    base = local_server.base_url
    html = tmp_path / "media.html"
    html.write_text(
        f'<img id="hero" src="{base}/img.png" srcset="{base}/img.png 1x, {base}/missing@2x.png 2x">'
        f'<picture><source id="dead" srcset="{base}/missing.webp"><img src="{base}/img.png"></picture>'
        f'<video id="vid" src="{base}/ok" poster="{base}/missing-poster.jpg"></video>'
        f'<object data="{base}/missing.pdf">Fallback text</object>',
        encoding="utf-8",
    )
    out = tmp_path / "media_clean.html"

    with LinkChecker(timeout=5, retries=0) as checker:
        report = process_html_file(
            str(html), checker, auto_action="unwrap", custom_output=str(out), all_tags=True, quiet=True
        )

    assert report.broken == 4
    cleaned = out.read_text(encoding="utf-8")
    # Broken srcset candidate removed, image kept with its working candidate.
    assert f'srcset="{base}/img.png 1x"' in cleaned and 'id="hero"' in cleaned
    # <source> whose only candidate was broken is removed entirely.
    assert 'id="dead"' not in cleaned and "missing.webp" not in cleaned
    # Broken poster removed, video kept.
    assert 'id="vid"' in cleaned and "poster" not in cleaned
    # <object> unwrapped, fallback content kept.
    assert "missing.pdf" not in cleaned and "Fallback text" in cleaned


def test_srcset_replace_keeps_descriptor(tmp_path: Path, local_server, monkeypatch) -> None:
    base = local_server.base_url
    html = tmp_path / "r.html"
    html.write_text(f'<img src="{base}/img.png" srcset="{base}/gone.png 2x">', encoding="utf-8")
    out = tmp_path / "r_out.html"
    monkeypatch.setattr("builtins.input", lambda _: "new.png")

    with LinkChecker(timeout=5, retries=0) as checker:
        process_html_file(
            str(html), checker, auto_action="replace", custom_output=str(out), all_tags=True, quiet=True
        )
    assert 'srcset="new.png 2x"' in out.read_text(encoding="utf-8")


def test_process_many_files_checks_shared_links_once(tmp_path: Path, local_server) -> None:
    base = local_server.base_url
    site = tmp_path / "site"
    site.mkdir()
    files = []
    for i in range(6):
        page = site / f"p{i}.html"
        page.write_text(f'<a href="{base}/dup">Dup</a><a href="{base}/broken">B{i}</a>', encoding="utf-8")
        files.append(str(page))

    with LinkChecker(timeout=5, workers=8, retries=0) as checker:
        reports = process_html_files(files, checker, workers=8, auto_action="check", quiet=True)

    assert [r.broken for r in reports] == [1] * 6
    assert [r.working for r in reports] == [1] * 6
    assert local_server.hits.get(("HEAD", "/dup"), 0) == 1
    assert local_server.hits.get(("HEAD", "/broken"), 0) == 1


def test_concurrent_checks_of_same_url_send_one_request(local_server) -> None:
    base = local_server.base_url
    barrier = threading.Barrier(8)
    results = []

    with LinkChecker(timeout=5, workers=8, retries=0) as checker:
        def worker() -> None:
            barrier.wait()
            results.append(checker.check_url(f"{base}/dup"))

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()

    assert len(results) == 8 and all(r.status == "ok" for r in results)
    assert local_server.hits.get(("HEAD", "/dup"), 0) == 1


def test_atomic_write_keeps_line_endings_and_unencodable_chars(tmp_path: Path) -> None:
    target = tmp_path / "out.html"
    _atomic_write_text(str(target), "<p>caf\u00e9 \u20ac</p>\r\n<p>x</p>\n", "latin-1")
    data = target.read_bytes()
    assert data == b"<p>caf\xe9 &#8364;</p>\r\n<p>x</p>\n"
    assert [p.name for p in tmp_path.iterdir()] == ["out.html"]  # no temp files left


def test_read_error_is_reported_and_other_files_still_processed(tmp_path: Path, local_server, monkeypatch) -> None:
    from auto_link import processor

    base = local_server.base_url
    good = tmp_path / "good.html"
    bad = tmp_path / "bad.html"
    good.write_text(f'<a href="{base}/ok">ok</a>', encoding="utf-8")
    bad.write_text("x", encoding="utf-8")

    real_read = processor.read_html_with_encoding

    def flaky_read(path: str):
        if path.endswith("bad.html"):
            raise PermissionError("denied")
        return real_read(path)

    monkeypatch.setattr(processor, "read_html_with_encoding", flaky_read)
    with LinkChecker(timeout=5, retries=0) as checker:
        reports = process_html_files([str(bad), str(good)], checker, auto_action="check", quiet=True)

    assert reports[0].error and reports[0].error_kind == "read"
    assert not reports[1].error and reports[1].working == 1
