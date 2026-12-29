"""Self-update mechanism for auto_link via GitHub + pip."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import sysconfig
from typing import List, Optional, Tuple

import requests

from . import __version__
from .console import CYAN, GREEN, RED, RESET, WHITE, YELLOW
from .i18n import t

from .project import GITHUB_ARCHIVE_URL, GITHUB_INIT_URL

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


def in_virtualenv() -> bool:
    """True when running inside a venv/virtualenv (including the ones pipx creates)."""
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix) or hasattr(sys, "real_prefix")


def is_externally_managed() -> bool:
    """
    PEP 668: distributions such as Debian, Ubuntu and Kali mark their system Python
    with an EXTERNALLY-MANAGED file, and pip then refuses to install into it.
    Virtual environments are never externally managed.
    """
    if in_virtualenv():
        return False
    try:
        stdlib = sysconfig.get_path("stdlib")
    except Exception:
        return False
    return bool(stdlib) and os.path.isfile(os.path.join(stdlib, "EXTERNALLY-MANAGED"))


def pip_command() -> List[str]:
    return [sys.executable, "-m", "pip", "install", "--upgrade", GITHUB_ARCHIVE_URL]


def pipx_command(pipx: str) -> List[str]:
    # --force reinstalls over an existing pipx install, so it works for first installs and upgrades.
    return [pipx, "install", "--force", GITHUB_ARCHIVE_URL]


def install_latest() -> bool:
    """
    Install the latest version with the method that works for this Python:
    pip inside virtual environments and normal installs, pipx on externally
    managed system Pythons (PEP 668), and pipx as a fallback if pip fails.
    Prints manual instructions when nothing works.
    """
    pipx = shutil.which("pipx")
    externally_managed = is_externally_managed()

    if externally_managed and not pipx:
        print(f"{RED}{t('upd.externally_managed')}{RESET}")
        print(f"{YELLOW}{t('upd.install_pipx')}{RESET}")
        print(f"    sudo apt install pipx\n    pipx ensurepath\n    pipx install {GITHUB_ARCHIVE_URL}")
        return False

    if externally_managed:
        print(f"{CYAN}{t('upd.using_pipx')}{RESET}")
        proc = subprocess.run(pipx_command(pipx), check=False)
        if proc.returncode == 0:
            print(f"{CYAN}{t('upd.pipx_path_hint')}{RESET}")
            return True
        print(f"{RED}{t('upd.pipx_fail', code=proc.returncode)}{RESET}")
        return False

    proc = subprocess.run(pip_command(), check=False)
    if proc.returncode == 0:
        return True

    if pipx and not in_virtualenv():
        print(f"{YELLOW}{t('upd.pip_fail_try_pipx', code=proc.returncode)}{RESET}")
        proc = subprocess.run(pipx_command(pipx), check=False)
        if proc.returncode == 0:
            print(f"{CYAN}{t('upd.pipx_path_hint')}{RESET}")
            return True

    print(f"{RED}{t('upd.pip_fail', code=proc.returncode)}{RESET}")
    print(
        f"{YELLOW}{t('upd.manual')}\n"
        f"    {sys.executable} -m pip install --upgrade {GITHUB_ARCHIVE_URL}\n"
        f"    pipx install --force {GITHUB_ARCHIVE_URL}{RESET}"
    )
    return False


def self_update() -> bool:
    """Check GitHub for a newer release and upgrade the installed package."""
    print(f"\n{CYAN}{t('upd.checking')}{RESET}")
    try:
        response = requests.get(GITHUB_INIT_URL, timeout=10)
        if response.status_code != 200:
            print(
                f"{RED}{t('upd.http_fail', code=response.status_code)}{RESET}"
            )
            return False

        remote_version = extract_remote_version(response.text)
        if not remote_version:
            print(f"{RED}{t('upd.no_version')}{RESET}")
            return False

        print(f"{t('upd.current')}{WHITE}{__version__}{RESET}")
        print(f"{t('upd.latest')}{WHITE}{remote_version}{RESET}")

        if parse_version(remote_version) <= parse_version(__version__):
            print(f"{GREEN}{t('upd.up_to_date')}{RESET}")
            return True

        print(f"{YELLOW}{t('upd.updating', version=remote_version)}{RESET}")
        if install_latest():
            print(f"{GREEN}{t('upd.success', version=remote_version)}{RESET}")
            return True
        return False

    except requests.exceptions.RequestException as exc:
        print(f"{RED}{t('upd.network', error=exc)}{RESET}")
        return False
    except OSError as exc:  # pip/pipx could not be started at all
        print(f"{RED}{t('upd.launch_fail', error=exc)}{RESET}")
        return False
