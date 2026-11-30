"""Command-line interface for auto_link."""

from __future__ import annotations

import argparse
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional, Sequence

from . import __version__
from .checker import LinkChecker
from .console import BOLD, CYAN, GREEN, RED, RESET, WHITE, YELLOW
from .processor import FileReport, collect_html_files, process_html_file
from .reporters import write_report
from .updater import self_update

GITHUB_REPO_URL = "https://github.com/tokaiteio1993-1988/auto_link"
GITHUB_ISSUES_URL = "https://github.com/tokaiteio1993-1988/auto_link/issues"
GITHUB_NEW_ISSUE_URL = "https://github.com/tokaiteio1993-1988/auto_link/issues/new"


def _has_graphical_browser() -> bool:
    """Avoid launching text-mode browsers (like lynx) inside headless Linux terminals."""
    if sys.platform.startswith("linux"):
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return True


def satisfaction_survey() -> None:
    """Print a short satisfaction survey on interactive terminals after execution."""
    print(f"\n{BOLD}{CYAN}{'-' * 60}{RESET}")
    print(f"{BOLD} Was auto_link useful to you?{RESET}")
    print(f"{CYAN}{'-' * 60}{RESET}")
    print(f" {GREEN}y{RESET}        -> Yes")
    print(f" {RED}n{RESET}        -> No")
    print(f" {YELLOW}s / skip{RESET} -> Skip (or press Enter)")

    try:
        answer = input("\nYour answer: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return

    if answer in ("y", "yes"):
        print(f"\n{GREEN}{BOLD}Thanks for using auto_link!{RESET}")
        print(f"{CYAN}If you liked it, consider giving it a star on GitHub:{RESET}")
        print(f"{WHITE}  {GITHUB_REPO_URL}{RESET}\n")
    elif answer in ("n", "no"):
        print(f"\n{YELLOW}{BOLD}Sorry it wasn't useful.{RESET}")
        print(f"{CYAN}Please report issues or suggest improvements on GitHub:{RESET}")
        print(f"{WHITE}{BOLD}  {GITHUB_ISSUES_URL}{RESET}")
        print(f"{CYAN}Or open a new issue directly:{RESET}")
        print(f"{WHITE}  {GITHUB_NEW_ISSUE_URL}{RESET}\n")

        if _has_graphical_browser():
            try:
                import webbrowser

                webbrowser.open(GITHUB_NEW_ISSUE_URL)
            except Exception:
                pass
    else:
        print()


def _positive_int(value: str) -> int:
    try:
        ivalue = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"'{value}' is not a valid integer") from exc
    if ivalue < 1:
        raise argparse.ArgumentTypeError("value must be >= 1")
    return ivalue


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="auto_link",
        description="Fast, multi-threaded broken link checker, auditor, and cleaner for HTML files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  auto_link index.html
  auto_link ./website_folder/ -r --only-broken
  auto_link doc.html --in-place --unwrap
  auto_link ./website_folder/ -r --check --report report.md
  auto_link ./website_folder/ -r --all-tags --exclude-domain linkedin.com --check
  auto_link --update
""",
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="Path to an HTML file or a directory containing HTML files",
    )
    parser.add_argument(
        "-r", "--recursive",
        action="store_true",
        help="Recursively scan subdirectories for HTML files",
    )
    parser.add_argument(
        "-w", "--workers",
        type=_positive_int,
        default=10,
        help="Number of concurrent checking threads (default: 10)",
    )
    parser.add_argument(
        "-t", "--timeout",
        type=_positive_int,
        default=8,
        help="HTTP request timeout in seconds (default: 8)",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=2,
        help="Number of retries for transient errors / HTTP 429 (default: 2)",
    )

    output_group = parser.add_mutually_exclusive_group()
    output_group.add_argument(
        "-o", "--output",
        default=None,
        help="Output destination path or directory",
    )
    output_group.add_argument(
        "-i", "--in-place",
        action="store_true",
        help="Overwrite target HTML file in place (creates .bak backup)",
    )

    parser.add_argument(
        "--check-local",
        action="store_true",
        help="Verify if local relative files referenced by links exist on disk",
    )
    parser.add_argument(
        "--all-tags",
        action="store_true",
        help="Also check <img>, <link>, <script>, <iframe>, <source>, <audio>, and <video> tags",
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="REGEX",
        help="Skip URLs matching this regular expression (can be repeated)",
    )
    parser.add_argument(
        "--exclude-domain",
        action="append",
        default=[],
        metavar="DOMAIN",
        help="Skip links pointing to this domain or its subdomains (can be repeated)",
    )

    action_group = parser.add_mutually_exclusive_group()
    action_group.add_argument(
        "--unwrap",
        action="store_const",
        dest="auto_action",
        const="unwrap",
        help="Non-interactive: automatically unwrap broken links (keeps anchor text)",
    )
    action_group.add_argument(
        "--decompose",
        action="store_const",
        dest="auto_action",
        const="decompose",
        help="Non-interactive: automatically remove broken tags completely",
    )
    action_group.add_argument(
        "--check", "--dry-run",
        action="store_const",
        dest="auto_action",
        const="check",
        help="Non-interactive audit mode: check links without modifying files (exits 1 if broken links exist)",
    )

    parser.add_argument(
        "--report",
        default=None,
        metavar="PATH",
        help="Export audit report to a file (format inferred from .json, .csv, .md)",
    )
    parser.add_argument(
        "--report-format",
        choices=("json", "csv", "md"),
        default=None,
        help="Explicit report format (overrides extension inference)",
    )
    parser.add_argument(
        "--only-broken",
        action="store_true",
        help="Only print broken and rate-limited links (hide working links)",
    )
    parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="Suppress detailed output (only print errors and broken file summaries)",
    )
    parser.add_argument(
        "--no-survey",
        action="store_true",
        help="Disable the interactive feedback prompt at the end of execution",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Check GitHub for updates and upgrade auto_link",
    )
    parser.add_argument(
        "-v", "--version",
        action="version",
        version=f"auto_link {__version__}",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.update:
        sys.exit(0 if self_update() else 1)

    if args.retries < 0:
        parser.error("--retries must be >= 0")

    if args.report_format and not args.report:
        parser.error("--report-format requires --report <PATH>")

    for pattern in args.ignore:
        try:
            re.compile(pattern)
        except re.error as exc:
            parser.error(f"Invalid --ignore regex '{pattern}': {exc}")

    if not args.target:
        parser.print_help()
        sys.exit(1)

    target_is_dir = os.path.isdir(args.target)
    if target_is_dir and args.output and os.path.isfile(args.output):
        print(
            f"{RED}[!] Error: Output path '{args.output}' is an existing file, "
            f"but target is a directory.{RESET}"
        )
        sys.exit(1)

    html_files = collect_html_files(args.target, recursive=args.recursive)
    if not html_files:
        print(f"{RED}[!] No HTML files found to process at '{args.target}'.{RESET}")
        sys.exit(1)

    if not args.quiet:
        print(f"{GREEN}[+] Found {len(html_files)} HTML file(s) to process.{RESET}")

    source_root = os.path.abspath(args.target) if target_is_dir else None
    site_root = source_root or (os.path.dirname(os.path.abspath(args.target)) or ".")

    reports: List[FileReport] = []

    with LinkChecker(
        timeout=args.timeout,
        check_local=args.check_local,
        base_dir=site_root,
        site_root=site_root,
        workers=args.workers,
        retries=args.retries,
        ignore_patterns=args.ignore,
        exclude_domains=args.exclude_domain,
    ) as checker, ThreadPoolExecutor(max_workers=args.workers) as executor:
        for html_file in html_files:
            file_report = process_html_file(
                html_file=html_file,
                checker=checker,
                workers=args.workers,
                auto_action=args.auto_action,
                in_place=args.in_place,
                custom_output=args.output,
                source_root=source_root,
                all_tags=args.all_tags,
                only_broken=args.only_broken,
                quiet=args.quiet,
                executor=executor,
            )
            reports.append(file_report)

    if args.report:
        try:
            fmt = write_report(reports, args.report, fmt=args.report_format)
            if not args.quiet:
                print(f"{CYAN}[i] Report exported ({fmt.upper()}) to: {args.report}{RESET}")
        except Exception as exc:
            print(f"{RED}[!] Failed to write report to '{args.report}': {exc}{RESET}")
            sys.exit(1)

    if not args.quiet:
        print(f"\n{BOLD}{GREEN}[OK] Finished processing all files!{RESET}\n")

    if (
        args.auto_action is None
        and not args.no_survey
        and not args.quiet
        and sys.stdin.isatty()
        and sys.stdout.isatty()
    ):
        satisfaction_survey()

    total_broken = sum(r.broken for r in reports)
    had_errors = any(r.error for r in reports)

    if had_errors or (args.auto_action == "check" and total_broken > 0):
        sys.exit(1)

    return 0
