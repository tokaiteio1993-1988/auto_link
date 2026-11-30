#!/usr/bin/env python3
"""
Backward-compatible launcher & v1 -> v2 migration shim for auto_link.

Allows users on legacy v1.x single-file installations to run `auto_link --update`
and automatically migrate to the modular v2.x package on next execution.
"""

from __future__ import annotations

import os
import subprocess
import sys

__version__ = "2.0.0"
GITHUB_ARCHIVE_URL = (
    "https://github.com/tokaiteio1993-1988/auto_link/archive/refs/heads/main.zip"
)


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


def _install_v2_package() -> bool:
    """Install the v2 package from GitHub using pip."""
    print(f"[+] Migrating auto_link to v{__version__} package...")
    proc = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--upgrade", GITHUB_ARCHIVE_URL],
        check=False,
    )
    if proc.returncode == 0:
        print(f"[OK] Successfully migrated to auto_link v{__version__}!")
        return True

    print(f"[!] Automatic migration via pip failed (exit code {proc.returncode}).")
    print("    Please upgrade manually with:")
    print(f"      {sys.executable} -m pip install --upgrade {GITHUB_ARCHIVE_URL}")
    print("    Or using pipx (recommended on Debian/Ubuntu):")
    print(f"      pipx install {GITHUB_ARCHIVE_URL}")
    return False


def main() -> None:
    try:
        pkg_main = _import_package_main()
    except ImportError:
        if not _install_v2_package():
            sys.exit(1)
        proc = subprocess.run(
            [sys.executable, "-m", "auto_link", *sys.argv[1:]],
            check=False,
        )
        sys.exit(proc.returncode)

    sys.exit(pkg_main() or 0)


if __name__ == "__main__":
    main()
