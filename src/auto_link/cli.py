"""Command-line interface for auto_link."""

from __future__ import annotations

import argparse
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import List, NoReturn, Optional, Sequence

from . import __version__
from .checker import LinkChecker
from .console import BOLD, CYAN, GREEN, RED, RESET, WHITE, YELLOW
from .i18n import (
    SUPPORTED_LANGUAGES,
    get_language,
    prompt_and_save_language,
    resolve_language,
    save_language,
    set_language,
    t,
    LANGUAGE_NAMES,
)
from .exit_codes import ExitCode
from .processor import ERROR_READ, ERROR_WRITE, FileReport, collect_html_files, process_html_files
from .reporters import write_report
from .updater import self_update

from .project import GITHUB_ISSUES_URL, GITHUB_NEW_ISSUE_URL, GITHUB_REPO_URL


def _has_graphical_browser() -> bool:
    """Avoid launching text-mode browsers (like lynx) inside headless Linux terminals."""
    if sys.platform.startswith("linux"):
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return True


def satisfaction_survey() -> None:
    """Print a short satisfaction survey on interactive terminals after execution."""
    print(f"\n{BOLD}{CYAN}{'-' * 60}{RESET}")
    print(f"{BOLD}{t('survey.title')}{RESET}")
    print(f"{CYAN}{'-' * 60}{RESET}")
    yes_key = t("survey.yes_key")
    skip_key = t("survey.skip_key")
    width = max(len(yes_key), len(skip_key), 1)
    print(f" {GREEN}{yes_key.ljust(width)}{RESET} -> {t('survey.yes')}")
    print(f" {RED}{'n'.ljust(width)}{RESET} -> {t('survey.no')}")
    print(f" {YELLOW}{skip_key.ljust(width)}{RESET} -> {t('survey.skip')}")

    try:
        answer = input(t("survey.prompt")).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return

    # In Spanish "s" means "sí"; in English it means "skip".
    yes_answers = {"y", "yes"} | ({"s", "si", "sí"} if get_language() == "es" else set())

    if answer in yes_answers:
        print(f"\n{GREEN}{BOLD}{t('survey.thanks')}{RESET}")
        print(f"{CYAN}{t('survey.star')}{RESET}")
        print(f"{WHITE}  {GITHUB_REPO_URL}{RESET}\n")
    elif answer in ("n", "no"):
        print(f"\n{YELLOW}{BOLD}{t('survey.sorry')}{RESET}")
        print(f"{CYAN}{t('survey.report')}{RESET}")
        print(f"{WHITE}{BOLD}  {GITHUB_ISSUES_URL}{RESET}")
        print(f"{CYAN}{t('survey.new_issue')}{RESET}")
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
        raise argparse.ArgumentTypeError(t("arg.invalid_int", value=value)) from exc
    if ivalue < 1:
        raise argparse.ArgumentTypeError(t("arg.min1"))
    return ivalue


class _HelpFormatter(argparse.RawDescriptionHelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):  # type: ignore[override]
        if prefix is None:
            prefix = t("arg.usage")
        return super().add_usage(usage, actions, groups, prefix)


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(int(ExitCode.USAGE), t("arg.error", prog=self.prog, message=message))


def build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="auto_link",
        description=t("arg.description"),
        formatter_class=_HelpFormatter,
        add_help=False,
        epilog=f"""{t('arg.examples')}
  auto_link index.html
  auto_link ./website_folder/ -r --only-broken
  auto_link doc.html --in-place --unwrap
  auto_link ./website_folder/ -r --check --report report.md
  auto_link ./website_folder/ -r --all-tags --exclude-domain linkedin.com --check
  auto_link --set-lang es
  auto_link --update
""",
    )
    parser._positionals.title = t("arg.positionals")
    parser._optionals.title = t("arg.options")

    parser.add_argument("-h", "--help", action="help", help=t("help.help"))
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help=t("help.target"),
    )
    parser.add_argument(
        "-r", "--recursive",
        action="store_true",
        help=t("help.recursive"),
    )
    parser.add_argument(
        "-w", "--workers",
        type=_positive_int,
        default=10,
        help=t("help.workers"),
    )
    parser.add_argument(
        "-t", "--timeout",
        type=_positive_int,
        default=8,
        help=t("help.timeout"),
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=2,
        help=t("help.retries"),
    )

    output_group = parser.add_mutually_exclusive_group()
    output_group.add_argument(
        "-o", "--output",
        default=None,
        help=t("help.output"),
    )
    output_group.add_argument(
        "-i", "--in-place",
        action="store_true",
        help=t("help.in_place"),
    )

    parser.add_argument(
        "--check-local",
        action="store_true",
        help=t("help.check_local"),
    )
    parser.add_argument(
        "--all-tags",
        action="store_true",
        help=t("help.all_tags"),
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="REGEX",
        help=t("help.ignore"),
    )
    parser.add_argument(
        "--exclude-domain",
        action="append",
        default=[],
        metavar="DOMAIN",
        help=t("help.exclude_domain"),
    )

    action_group = parser.add_mutually_exclusive_group()
    action_group.add_argument(
        "--unwrap",
        action="store_const",
        dest="auto_action",
        const="unwrap",
        help=t("help.unwrap"),
    )
    action_group.add_argument(
        "--decompose",
        action="store_const",
        dest="auto_action",
        const="decompose",
        help=t("help.decompose"),
    )
    action_group.add_argument(
        "--check", "--dry-run",
        action="store_const",
        dest="auto_action",
        const="check",
        help=t("help.check"),
    )

    parser.add_argument(
        "--report",
        default=None,
        metavar="PATH",
        help=t("help.report"),
    )
    parser.add_argument(
        "--report-format",
        choices=("json", "csv", "md"),
        default=None,
        help=t("help.report_format"),
    )
    parser.add_argument(
        "--only-broken",
        action="store_true",
        help=t("help.only_broken"),
    )
    parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help=t("help.quiet"),
    )
    parser.add_argument(
        "--no-survey",
        action="store_true",
        help=t("help.no_survey"),
    )
    parser.add_argument(
        "--lang",
        choices=SUPPORTED_LANGUAGES,
        default=None,
        help=t("help.lang"),
    )
    parser.add_argument(
        "--set-lang",
        nargs="?",
        const="ask",
        choices=(*SUPPORTED_LANGUAGES, "ask"),
        default=None,
        metavar="{en,es}",
        help=t("help.set_lang"),
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help=t("help.update"),
    )
    parser.add_argument(
        "-v", "--version",
        action="version",
        version=f"auto_link {__version__}",
        help=t("help.version"),
    )
    return parser


def _pre_parse_language(argv: Sequence[str]) -> tuple:
    """Read --lang / --set-lang before building the (translated) parser."""
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--lang", default=None)
    pre.add_argument("--set-lang", nargs="?", const="ask", default=None)
    known, _ = pre.parse_known_args(argv)
    return known.lang, known.set_lang


def _fail(code: ExitCode) -> NoReturn:
    sys.exit(int(code))


def _final_exit_code(reports: Sequence[FileReport], check_mode: bool, report_failed: bool) -> ExitCode:
    """Combine every problem of the run into one exit code: the highest code wins."""
    codes = [ExitCode.OK]
    if check_mode and any(r.broken for r in reports):
        codes.append(ExitCode.BROKEN_LINKS)
    if any(r.error_kind == ERROR_READ for r in reports):
        codes.append(ExitCode.READ_ERROR)
    if any(r.error_kind == ERROR_WRITE for r in reports):
        codes.append(ExitCode.WRITE_ERROR)
    if any(r.error and r.error_kind is None for r in reports):  # third-party reports
        codes.append(ExitCode.WRITE_ERROR)
    if report_failed:
        codes.append(ExitCode.REPORT_ERROR)
    return max(codes)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """
    CLI entry point. Returns 0 on success; any failure ends with SystemExit carrying
    one of the ExitCode values (see auto_link.exit_codes and the README).
    """
    try:
        return _run(argv)
    except SystemExit:
        raise
    except KeyboardInterrupt:
        try:
            print(f"\n{YELLOW}{t('main.interrupted')}{RESET}", file=sys.stderr)
        except Exception:
            pass
        _fail(ExitCode.INTERRUPTED)
    except BrokenPipeError:
        # Output was closed early (e.g. `auto_link ... | head`): stop quietly.
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except Exception:
            pass
        _fail(ExitCode.OUTPUT_CLOSED)
    except MemoryError:
        print(f"{RED}{t('main.out_of_memory')}{RESET}", file=sys.stderr)
        _fail(ExitCode.INTERNAL_ERROR)
    except Exception as exc:
        print(
            f"{RED}{t('main.internal_error', error=f'{type(exc).__name__}: {exc}')}{RESET}\n"
            f"{t('main.internal_hint', url=GITHUB_NEW_ISSUE_URL)}",
            file=sys.stderr,
        )
        if os.environ.get("AUTO_LINK_DEBUG"):
            import traceback

            traceback.print_exc()
        _fail(ExitCode.INTERNAL_ERROR)


def _run(argv: Optional[Sequence[str]] = None) -> int:
    argv_list = list(sys.argv[1:] if argv is None else argv)
    cli_lang, set_lang = _pre_parse_language(argv_list)

    # Only ask on first run when the user isn't explicitly managing the language.
    resolve_language(cli_lang if cli_lang in SUPPORTED_LANGUAGES else None,
                     allow_prompt=set_lang is None)

    parser = build_parser()
    args = parser.parse_args(argv_list)

    if args.set_lang:
        if args.set_lang == "ask":
            prompt_and_save_language(default=get_language())
        else:
            set_language(args.set_lang)
            try:
                save_language(args.set_lang)
                print(t("lang.saved", name=LANGUAGE_NAMES[args.set_lang]))
            except OSError as exc:
                print(t("lang.save_failed", error=exc))
                _fail(ExitCode.CONFIG_ERROR)
        return 0

    if args.update:
        if self_update():
            sys.exit(int(ExitCode.OK))
        _fail(ExitCode.UPDATE_ERROR)

    if args.retries < 0:
        parser.error(t("err.retries"))

    if args.report_format and not args.report:
        parser.error(t("err.report_format"))

    for pattern in args.ignore:
        try:
            re.compile(pattern)
        except re.error as exc:
            parser.error(t("err.ignore_regex", pattern=pattern, error=exc))

    if not args.target:
        parser.print_help()
        _fail(ExitCode.USAGE)

    target_is_dir = os.path.isdir(args.target)
    if target_is_dir and args.output and os.path.isfile(args.output):
        print(f"{RED}{t('main.output_is_file', output=args.output)}{RESET}")
        _fail(ExitCode.USAGE)

    html_files = collect_html_files(args.target, recursive=args.recursive)
    if not html_files:
        print(f"{RED}{t('main.no_files', target=args.target)}{RESET}")
        _fail(ExitCode.NO_INPUT)

    if not args.quiet:
        print(f"{GREEN}{t('main.found', count=len(html_files))}{RESET}")

    source_root = os.path.abspath(args.target) if target_is_dir else None
    site_root = source_root or (os.path.dirname(os.path.abspath(args.target)) or ".")

    reports: List[FileReport] = []

    executor = ThreadPoolExecutor(max_workers=args.workers)
    interrupted = False
    try:
        with LinkChecker(
            timeout=args.timeout,
            check_local=args.check_local,
            base_dir=site_root,
            site_root=site_root,
            workers=args.workers,
            retries=args.retries,
            ignore_patterns=args.ignore,
            exclude_domains=args.exclude_domain,
        ) as checker:
            reports = process_html_files(
                html_files,
                checker,
                executor=executor,
                workers=args.workers,
                auto_action=args.auto_action,
                in_place=args.in_place,
                custom_output=args.output,
                source_root=source_root,
                all_tags=args.all_tags,
                only_broken=args.only_broken,
                quiet=args.quiet,
            )
    except KeyboardInterrupt:
        interrupted = True
        raise
    finally:
        # On Ctrl+C, drop queued checks instead of waiting for all of them to finish.
        executor.shutdown(wait=not interrupted, cancel_futures=interrupted)

    report_failed = False
    if args.report:
        try:
            fmt = write_report(reports, args.report, fmt=args.report_format)
            if not args.quiet:
                print(f"{CYAN}{t('main.report_ok', fmt=fmt.upper(), path=args.report)}{RESET}")
        except Exception as exc:
            print(f"{RED}{t('main.report_fail', path=args.report, error=exc)}{RESET}")
            report_failed = True

    if not args.quiet:
        print(f"\n{BOLD}{GREEN}{t('main.finished')}{RESET}\n")

    if (
        args.auto_action is None
        and not args.no_survey
        and not args.quiet
        and sys.stdin.isatty()
        and sys.stdout.isatty()
    ):
        satisfaction_survey()

    code = _final_exit_code(reports, check_mode=args.auto_action == "check", report_failed=report_failed)
    if code != ExitCode.OK:
        _fail(code)
    return 0
