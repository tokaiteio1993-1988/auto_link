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


def test_self_update_upgrades_when_newer(monkeypatch) -> None:
    monkeypatch.setattr(updater, "is_externally_managed", lambda: False)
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


def _newer_remote():
    return MagicMock(status_code=200, text='__version__ = "9.9.9"\n')


def test_externally_managed_python_uses_pipx(monkeypatch) -> None:
    monkeypatch.setattr(updater, "is_externally_managed", lambda: True)
    monkeypatch.setattr(updater.shutil, "which", lambda name: "/usr/bin/pipx" if name == "pipx" else None)
    with patch.object(updater.requests, "get", return_value=_newer_remote()), patch.object(
        updater.subprocess, "run", return_value=MagicMock(returncode=0)
    ) as mock_run:
        assert updater.self_update() is True
    cmd = mock_run.call_args[0][0]
    assert cmd == ["/usr/bin/pipx", "install", "--force", updater.GITHUB_ARCHIVE_URL]


def test_externally_managed_without_pipx_prints_steps(monkeypatch, capsys) -> None:
    monkeypatch.setattr(updater, "is_externally_managed", lambda: True)
    monkeypatch.setattr(updater.shutil, "which", lambda name: None)
    with patch.object(updater.requests, "get", return_value=_newer_remote()), patch.object(
        updater.subprocess, "run"
    ) as mock_run:
        assert updater.self_update() is False
        mock_run.assert_not_called()
    out = capsys.readouterr().out
    assert "PEP 668" in out and "sudo apt install pipx" in out and "pipx install" in out


def test_pip_failure_falls_back_to_pipx(monkeypatch) -> None:
    monkeypatch.setattr(updater, "is_externally_managed", lambda: False)
    monkeypatch.setattr(updater, "in_virtualenv", lambda: False)
    monkeypatch.setattr(updater.shutil, "which", lambda name: "pipx" if name == "pipx" else None)
    results = [MagicMock(returncode=1), MagicMock(returncode=0)]
    with patch.object(updater.requests, "get", return_value=_newer_remote()), patch.object(
        updater.subprocess, "run", side_effect=results
    ) as mock_run:
        assert updater.self_update() is True
    assert mock_run.call_count == 2
    assert "pip" in mock_run.call_args_list[0][0][0]
    assert mock_run.call_args_list[1][0][0][:2] == ["pipx", "install"]


def test_is_externally_managed_detects_marker(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(updater, "in_virtualenv", lambda: False)
    monkeypatch.setattr(updater.sysconfig, "get_path", lambda name: str(tmp_path))
    assert updater.is_externally_managed() is False
    (tmp_path / "EXTERNALLY-MANAGED").write_text("[externally-managed]\n", encoding="utf-8")
    assert updater.is_externally_managed() is True
    monkeypatch.setattr(updater, "in_virtualenv", lambda: True)
    assert updater.is_externally_managed() is False


def test_shim_uses_pipx_on_externally_managed_python(monkeypatch) -> None:
    import importlib.util

    shim_path = Path(__file__).resolve().parent.parent / "auto_link.py"
    spec = importlib.util.spec_from_file_location("auto_link_shim", shim_path)
    shim = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shim)

    monkeypatch.setattr(shim, "_is_externally_managed", lambda: True)
    monkeypatch.setattr(shim.shutil, "which", lambda name: "/usr/bin/pipx" if name == "pipx" else None)
    with patch.object(shim.subprocess, "run", return_value=MagicMock(returncode=0)) as mock_run:
        assert shim._install_v2_package() == "pipx"
    assert mock_run.call_args[0][0] == ["/usr/bin/pipx", "install", "--force", shim.GITHUB_ARCHIVE_URL]

    monkeypatch.setattr(shim.shutil, "which", lambda name: None)
    with patch.object(shim.subprocess, "run") as mock_run:
        assert shim._install_v2_package() is None
        mock_run.assert_not_called()
