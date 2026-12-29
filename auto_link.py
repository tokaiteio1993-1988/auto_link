#!/usr/bin/env python3
"""
Backward-compatible launcher & v1 -> v2 migration shim for auto_link.

Allows users on legacy v1.x single-file installations to run `auto_link --update`
and automatically migrate to the modular v2.x package on next execution.

Install method:
- normal Python or virtual environment: pip
- system Python managed by the OS (PEP 668: Debian, Ubuntu, Kali...): pipx
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import sysconfig

__version__ = "2.2.0"
GITHUB_ARCHIVE_URL = (
    "https://github.com/tokaiteio1993-1988/auto_link/archive/refs/heads/main.zip"
)
# Set when this shim hands over to another auto_link executable, so two old
# shims on PATH can never call each other forever.
_DELEGATED_ENV = "AUTO_LINK_SHIM_DELEGATED"


def _import_package_main():
    """Import auto_link.cli.main without being shadowed by this root script."""
    script_dir = os.path.dirname(os.path.realpath(__file__))
    src_dir = os.path.join(script_dir, "src")

    cleaned = [
        p for p in sys.path
        if os.path.realpath(p or os.getcwd()) != script_dir
    ]
    if os.path.isdir(os.path.join(src_dir, "auto_link")):
        cleaned.insert(0, src_dir)

    old_path = sys.path[:]
    sys.path[:] = cleaned
    try:
        if sys.modules.get("auto_link") is sys.modules.get(__name__):
            del sys.modules["auto_link"]
        from auto_link.cli import main as pkg_main

        return pkg_main
    except ImportError:
        sys.path[:] = old_path
        raise


def _in_virtualenv() -> bool:
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix) or hasattr(sys, "real_prefix")


def _is_externally_managed() -> bool:
    """PEP 668: the OS marks its Python with EXTERNALLY-MANAGED and pip refuses to install."""
    if _in_virtualenv():
        return False
    try:
        stdlib = sysconfig.get_path("stdlib")
    except Exception:
        return False
    return bool(stdlib) and os.path.isfile(os.path.join(stdlib, "EXTERNALLY-MANAGED"))


def _pipx_bin_dir() -> str:
    return os.environ.get("PIPX_BIN_DIR") or os.path.join(os.path.expanduser("~"), ".local", "bin")


def _find_other_install() -> str | None:
    """
    Find another auto_link executable (for example the one pipx installs in
    ~/.local/bin) that is not this script, even if that folder is not on PATH yet.
    """
    if os.environ.get(_DELEGATED_ENV):
        return None
    me = os.path.realpath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    this_file = os.path.realpath(__file__)
    names = ("auto_link.exe", "auto_link") if os.name == "nt" else ("auto_link",)
    dirs = os.environ.get("PATH", "").split(os.pathsep) + [_pipx_bin_dir()]

    seen = set()
    for directory in dirs:
        if not directory or directory in seen:
            continue
        seen.add(directory)
        for name in names:
            candidate = os.path.join(directory, name)
            real = os.path.realpath(candidate)
            if real in (me, this_file):
                continue
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
    return None


def _run_delegate(executable: str) -> int:
    env = dict(os.environ, **{_DELEGATED_ENV: "1"})
    return subprocess.run([executable, *sys.argv[1:]], check=False, env=env).returncode


def _print_manual_steps() -> None:
    print("    Please install it manually:")
    if _is_externally_managed():
        print("      sudo apt install pipx")
        print("      pipx ensurepath")
        print(f"      pipx install --force {GITHUB_ARCHIVE_URL}")
    else:
        print(f"      {sys.executable} -m pip install --upgrade {GITHUB_ARCHIVE_URL}")
        print("    Or using pipx:")
        print(f"      pipx install --force {GITHUB_ARCHIVE_URL}")
    print(f"    Then delete this old launcher so it no longer shadows the new command:")
    print(f"      {os.path.realpath(__file__)}")


def _install_v2_package() -> str | None:
    """
    Install the v2 package. Returns "pip" or "pipx" (how it was installed) on success,
    or None on failure.
    """
    print(f"[+] Migrating auto_link to v{__version__} package...")
    pipx = shutil.which("pipx")

    try:
        if _is_externally_managed():
            if not pipx:
                print("[!] This system Python is managed by the OS (PEP 668), so pip cannot")
                print("    install into it, and pipx is not installed.")
                _print_manual_steps()
                return None
            print("[i] System Python is managed by the OS (PEP 668): installing with pipx...")
            proc = subprocess.run([pipx, "install", "--force", GITHUB_ARCHIVE_URL], check=False)
            if proc.returncode == 0:
                return "pipx"
            print(f"[!] pipx failed (exit code {proc.returncode}).")
            _print_manual_steps()
            return None

        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", GITHUB_ARCHIVE_URL],
            check=False,
        )
        if proc.returncode == 0:
            return "pip"
        if pipx:
            print(f"[!] pip failed (exit code {proc.returncode}); trying pipx...")
            proc = subprocess.run([pipx, "install", "--force", GITHUB_ARCHIVE_URL], check=False)
            if proc.returncode == 0:
                return "pipx"
    except OSError as exc:
        print(f"[!] Could not start the installer: {exc}")
        _print_manual_steps()
        return None

    print(f"[!] Automatic migration failed (exit code {proc.returncode}).")
    _print_manual_steps()
    return None


def main() -> None:
    try:
        pkg_main = _import_package_main()
    except ImportError:
        # Already installed elsewhere (e.g. with pipx)? Hand over instead of reinstalling.
        other = _find_other_install()
        if other:
            sys.exit(_run_delegate(other))

        method = _install_v2_package()
        if method is None:
            sys.exit(7)  # ExitCode.UPDATE_ERROR
        print(f"[OK] Successfully migrated to auto_link v{__version__}!")

        if method == "pipx":
            other = _find_other_install()
            print("[i] Delete this old launcher so the pipx command is used from now on:")
            print(f"      {os.path.realpath(__file__)}")
            if other:
                sys.exit(_run_delegate(other))
            sys.exit(0)

        proc = subprocess.run(
            [sys.executable, "-m", "auto_link", *sys.argv[1:]],
            check=False,
        )
        sys.exit(proc.returncode)

    sys.exit(pkg_main() or 0)


if __name__ == "__main__":
    main()
