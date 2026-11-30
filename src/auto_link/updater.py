"""Self-update mechanism for auto_link via GitHub + pip."""

from __future__ import annotations

import re
import subprocess
import sys
from typing import Optional, Tuple

import requests

from . import __version__
from .console import CYAN, GREEN, RED, RESET, WHITE, YELLOW

GITHUB_INIT_URL = (
    "https://raw.githubusercontent.com/tokaiteio1993-1988/auto_link/main/src/auto_link/__init__.py"
)
GITHUB_ARCHIVE_URL = (
    "https://github.com/tokaiteio1993-1988/auto_link/archive/refs/heads/main.zip"
)

_STAGE_RANK = {
    "dev": -4,
    "a": -3,
    "alpha": -3,
    "b": -2,
    "beta": -2,
    "rc": -1,
    None: 0,
    "post": 1,
}

_VERSION_RE = re.compile(
    r"^\s*v?(?P<release>\d+(?:\.\d+)*)"
    r"(?:[-._]?(?P<stage>dev|alpha|beta|rc|a|b|post)[-._]?(?P<num>\d*))?",
    re.IGNORECASE,
)


def parse_version(version_str: Optional[str]) -> Tuple[Tuple[int, ...], int, int]:
    """
    Parse a PEP 440 / SemVer version string into a comparable tuple.
    Ensures pre-releases sort below final releases (e.g. 2.1.0rc1 < 2.1.0 < 2.1.0.post1).
    """
    if not version_str:
        return ((0,), 0, 0)

    match = _VERSION_RE.match(version_str.strip())
    if not match:
        return ((0,), 0, 0)

    release = tuple(int(p) for p in match.group("release").split("."))
    stage_raw = match.group("stage")
    stage = _STAGE_RANK[stage_raw.lower() if stage_raw else None]
    num = int(match.group("num") or 0)
    return (release, stage, num)


def extract_remote_version(text: str) -> Optional[str]:
    """Extract __version__ from remote src/auto_link/__init__.py text."""
    match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    return match.group(1).strip() if match else None


def self_update() -> bool:
    """Check GitHub for a newer release and upgrade the installed package via pip."""
    print(f"\n{CYAN}[+] Checking for updates from GitHub...{RESET}")
    try:
        response = requests.get(GITHUB_INIT_URL, timeout=10)
        if response.status_code != 200:
            print(
                f"{RED}[!] Failed to check for updates from GitHub (HTTP {response.status_code}).{RESET}"
            )
            return False

        remote_version = extract_remote_version(response.text)
        if not remote_version:
            print(f"{RED}[!] Could not determine remote version from GitHub.{RESET}")
            return False

        print(f"Current version: {WHITE}{__version__}{RESET}")
        print(f"Latest version:  {WHITE}{remote_version}{RESET}")

        if parse_version(remote_version) <= parse_version(__version__):
            print(f"{GREEN}[OK] auto_link is already up to date!{RESET}")
            return True

        print(f"{YELLOW}[*] Newer version ({remote_version}) available! Updating via pip...{RESET}")
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", GITHUB_ARCHIVE_URL],
            check=False,
        )
        if proc.returncode == 0:
            print(f"{GREEN}[OK] Successfully updated auto_link to version {remote_version}!{RESET}")
            return True

        print(f"{RED}[!] pip failed to install the update (exit code {proc.returncode}).{RESET}")
        print(
            f"{YELLOW}[i] You can update manually with:\n"
            f"    {sys.executable} -m pip install --upgrade {GITHUB_ARCHIVE_URL}{RESET}"
        )
        return False

    except requests.exceptions.RequestException as exc:
        print(f"{RED}[!] Network error while checking for updates: {exc}{RESET}")
        return False
