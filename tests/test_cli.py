"""End-to-end CLI tests for auto_link.cli."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from auto_link import __version__
from auto_link.cli import main


def test_cli_check_exit_codes_and_report(tmp_path: Path, local_server) -> None:
    base = local_server.base_url
    broken_html = tmp_path / "broken.html"
    broken_html.write_text(
        f'<a href="{base}/ok">OK</a><a href="{base}/broken">Bad</a>',
        encoding="utf-8",
    )
    report_file = tmp_path / "audit.json"

    with pytest.raises(SystemExit) as exc:
        main([str(broken_html), "--check", "--retries", "0", "--report", str(report_file), "--quiet"])
    assert exc.value.code == 1
    assert report_file.is_file()
    payload = json.loads(report_file.read_text(encoding="utf-8"))
    assert payload["summary"]["broken"] == 1

    ok_html = tmp_path / "ok.html"
    ok_html.write_text(f'<a href="{base}/ok">OK</a>', encoding="utf-8")
    assert main([str(ok_html), "--dry-run", "--retries", "0", "--quiet"]) == 0


def test_cli_exclude_and_ignore_flags(tmp_path: Path, local_server) -> None:
    base = local_server.base_url
    html = tmp_path / "filtered.html"
    html.write_text(
        f'<a href="{base}/ok">OK</a>'
        '<a href="https://www.linkedin.com/in/demo">LinkedIn</a>'
        f'<a href="{base}/broken">IgnoredBroken</a>',
        encoding="utf-8",
    )
    rc = main([
        str(html),
        "--check",
        "--exclude-domain", "linkedin.com",
        "--ignore", r"/broken$",
        "--retries", "0",
        "--quiet",
    ])
    assert rc == 0


def test_cli_argument_validation(tmp_path: Path) -> None:
    html = tmp_path / "a.html"
    html.write_text("<a href='https://example.com'>x</a>", encoding="utf-8")

    with pytest.raises(SystemExit) as exc:
        main([str(html), "--unwrap", "--decompose"])
    assert exc.value.code == 2

    with pytest.raises(SystemExit) as exc:
        main([str(html), "-i", "-o", str(tmp_path / "out.html")])
    assert exc.value.code == 2

    with pytest.raises(SystemExit) as exc:
        main([str(html), "-w", "0"])
    assert exc.value.code == 2

    with pytest.raises(SystemExit) as exc:
        main([str(html), "--ignore", "[invalid-regex"])
    assert exc.value.code == 2


def test_module_invocation_version(tmp_path: Path) -> None:
    # Run outside repo root so Python executes the installed package (__main__.py), not auto_link.py shim
    proc = subprocess.run(
        [sys.executable, "-m", "auto_link", "--version"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert proc.returncode == 0
    assert f"auto_link {__version__}" in proc.stdout


def test_satisfaction_survey(monkeypatch, capsys) -> None:
    import webbrowser
    from unittest.mock import MagicMock

    from auto_link import cli

    mock_open = MagicMock()
    monkeypatch.setattr(webbrowser, "open", mock_open)
    monkeypatch.setattr(cli, "_has_graphical_browser", lambda: True)

    # Positive answer ("y") prints thank-you message and does not open browser
    monkeypatch.setattr("builtins.input", lambda _: "y")
    cli.satisfaction_survey()
    out_y = capsys.readouterr().out
    assert "Thanks for using auto_link!" in out_y
    assert cli.GITHUB_REPO_URL in out_y
    mock_open.assert_not_called()

    # Negative answer ("n") opens GITHUB_NEW_ISSUE_URL in browser
    monkeypatch.setattr("builtins.input", lambda _: "n")
    cli.satisfaction_survey()
    out_n = capsys.readouterr().out
    assert cli.GITHUB_NEW_ISSUE_URL in out_n
    mock_open.assert_called_once_with(cli.GITHUB_NEW_ISSUE_URL)

    # Skip answer ("s") neither prints thank-you message nor opens browser
    mock_open.reset_mock()
    monkeypatch.setattr("builtins.input", lambda _: "s")
    cli.satisfaction_survey()
    out_s = capsys.readouterr().out
    assert "Thanks for using auto_link!" not in out_s
    mock_open.assert_not_called()
