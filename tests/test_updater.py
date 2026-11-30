"""Unit tests for auto_link.updater."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from auto_link import __version__, updater


def test_parse_version_and_extract_remote_version() -> None:
    assert updater.parse_version("2.1.0") > updater.parse_version("2.0.0")
    assert updater.parse_version("2.10.0") > updater.parse_version("2.2.0")
    assert updater.parse_version("2.1.0rc1") < updater.parse_version("2.1.0")
    assert updater.parse_version("2.1.0a1") < updater.parse_version("2.1.0b1") < updater.parse_version("2.1.0rc1")
    assert updater.parse_version("2.1.0dev1") < updater.parse_version("2.1.0a1")
    assert updater.parse_version("2.1.0") < updater.parse_version("2.1.0.post1")

    assert updater.extract_remote_version('__version__ = "2.1.3"\n') == "2.1.3"
    assert updater.extract_remote_version("# no version here\n") is None


def test_self_update_already_up_to_date_and_no_downgrade() -> None:
    older = MagicMock(status_code=200, text='__version__ = "1.2.0"\n')
    with patch.object(updater.requests, "get", return_value=older), patch.object(
        updater.subprocess, "run"
    ) as mock_run:
        assert updater.self_update() is True
        mock_run.assert_not_called()


def test_self_update_upgrades_when_newer() -> None:
    newer = MagicMock(status_code=200, text='__version__ = "9.9.9"\n')
    ok_proc = MagicMock(returncode=0)
    with patch.object(updater.requests, "get", return_value=newer), patch.object(
        updater.subprocess, "run", return_value=ok_proc
    ) as mock_run:
        assert updater.self_update() is True
        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0]
        assert "pip" in cmd and "--upgrade" in cmd and updater.GITHUB_ARCHIVE_URL in cmd


def test_legacy_shim_version_matches_package() -> None:
    shim_path = Path(__file__).resolve().parent.parent / "auto_link.py"
    shim_text = shim_path.read_text(encoding="utf-8")
    found = None
    for line in shim_text.splitlines():
        if line.startswith("__version__"):
            found = line.split("=", 1)[1].strip().strip('"').strip("'")
            break
    assert found == __version__
