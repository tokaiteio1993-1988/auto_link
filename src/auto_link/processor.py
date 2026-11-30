"""HTML file discovery, parsing, concurrent checking, and safe cleaning."""

from __future__ import annotations

import os
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag

from .checker import IGNORED_SCHEMES, CheckResult, LinkChecker, resolve_with_base
from .console import BLUE, BOLD, CYAN, GREEN, RED, RESET, WHITE, YELLOW

TAG_ATTRS_DEFAULT: Tuple[Tuple[str, str], ...] = (("a", "href"),)
TAG_ATTRS_ALL: Tuple[Tuple[str, str], ...] = (
    ("a", "href"),
    ("img", "src"),
    ("link", "href"),
    ("script", "src"),
    ("iframe", "src"),
    ("source", "src"),
    ("audio", "src"),
    ("video", "src"),
)
VOID_OR_ASSET_TAGS = frozenset({"img", "link", "script", "iframe", "source", "audio", "video"})


@dataclass
class LinkRecord:
    """Detailed audit entry for a single link occurrence."""

    file: str
    tag: str
    attr: str
    url: str
    resolved_url: str
    status: str
    reason: str


@dataclass
class FileReport:
    """Summary and records for a processed HTML file."""

    file: str
    total: int = 0
    broken: int = 0
    warnings: int = 0
    working: int = 0
    ignored: int = 0
    error: bool = False
    records: List[LinkRecord] = field(default_factory=list)


def read_html_with_encoding(html_file: str) -> Tuple[str, str]:
    """Read an HTML file preserving its encoding (including UTF-8 BOM) without dropping bytes."""
    with open(html_file, "rb") as f:
        raw_bytes = f.read()

    has_utf8_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
    try:
        return raw_bytes.decode("utf-8-sig"), ("utf-8-sig" if has_utf8_bom else "utf-8")
    except UnicodeDecodeError:
        pass

    head_sample = raw_bytes[:4096].decode("ascii", errors="ignore")
    match = re.search(r'charset=["\']?\s*([a-zA-Z0-9._-]+)', head_sample, re.IGNORECASE)
    if match:
        declared = match.group(1).strip()
        try:
            return raw_bytes.decode(declared), declared
        except (LookupError, UnicodeDecodeError):
            pass

    for fallback in ("cp1252", "latin-1"):
        try:
            return raw_bytes.decode(fallback), fallback
        except UnicodeDecodeError:
            continue

    return raw_bytes.decode("utf-8", errors="replace"), "utf-8"


def collect_html_files(target_path: str, recursive: bool = False) -> List[str]:
    """Scan target_path and return a sorted list of absolute HTML file paths."""
    if os.path.isfile(target_path):
        if not target_path.lower().endswith((".html", ".htm")):
            print(
                f"{RED}[!] Error: File '{target_path}' does not have an HTML extension (.html, .htm).{RESET}"
            )
            return []
        return [os.path.abspath(target_path)]

    if os.path.isdir(target_path):
        matched_files: List[str] = []
        if recursive:
            for root, _, files in os.walk(target_path):
                for filename in files:
                    lower = filename.lower()
                    if lower.endswith((".html", ".htm")) and not lower.startswith("cleaned_"):
                        matched_files.append(os.path.abspath(os.path.join(root, filename)))
        else:
            for item in os.listdir(target_path):
                full_path = os.path.join(target_path, item)
                lower = item.lower()
                if (
                    os.path.isfile(full_path)
                    and lower.endswith((".html", ".htm"))
                    and not lower.startswith("cleaned_")
                ):
                    matched_files.append(os.path.abspath(full_path))

        matched_files.sort()
        return matched_files

    print(f"{RED}[!] Error: Path '{target_path}' was not found.{RESET}")
    return []


def extract_base_href(soup: BeautifulSoup) -> Optional[str]:
    """Return the document's <base href="..."> value if present."""
    base_tag = soup.find("base", href=True)
    if base_tag and isinstance(base_tag, Tag):
        href = base_tag.get("href")
        if isinstance(href, str) and href.strip():
            return href.strip()
    return None


def _resolve_output_path(
    html_file: str,
    custom_output: Optional[str],
    in_place: bool,
    source_root: Optional[str] = None,
) -> str:
    """Compute output file path safely, preserving subdirectory structure for multi-file runs."""
    if custom_output:
        if source_root:
            rel_path = os.path.relpath(html_file, source_root)
            output_file = os.path.join(custom_output, rel_path)
        elif os.path.isdir(custom_output) or custom_output.endswith(("/", "\\")):
            output_file = os.path.join(custom_output, os.path.basename(html_file))
        else:
            output_file = custom_output

        parent_dir = os.path.dirname(output_file)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        return output_file

    if in_place:
        return html_file

    dir_name = os.path.dirname(html_file)
    base_name = "cleaned_" + os.path.basename(html_file)
    return os.path.join(dir_name, base_name) if dir_name else base_name


def _copy_unchanged_to_output(
    html_file: str,
    custom_output: Optional[str],
    source_root: Optional[str],
    quiet: bool,
    report: FileReport,
) -> None:
    """When -o/--output is used, copy unmodified HTML files byte-for-byte so the output tree is complete."""
    if not custom_output:
        return
    try:
        output_file = _resolve_output_path(
            html_file=html_file,
            custom_output=custom_output,
            in_place=False,
            source_root=source_root,
        )
        if os.path.abspath(output_file) != os.path.abspath(html_file):
            shutil.copy2(html_file, output_file)
            if not quiet:
                print(f"{CYAN}[i] Copied unchanged document to: {output_file}{RESET}")
    except Exception as exc:
        print(f"{RED}[!] Error copying unchanged file to output: {exc}{RESET}")
        report.error = True


def _unwrap_tag(tag: Tag) -> bool:
    """Unwrap an <a> tag (keeping anchor text) or safely remove a broken void/asset tag."""
    if tag.parent is None:
        return False
    if tag.name in VOID_OR_ASSET_TAGS:
        tag.decompose()
    else:
        tag.unwrap()
    return True


def process_html_file(
    html_file: str,
    checker: LinkChecker,
    workers: int = 10,
    auto_action: Optional[str] = None,
    in_place: bool = False,
    custom_output: Optional[str] = None,
    source_root: Optional[str] = None,
    all_tags: bool = False,
    only_broken: bool = False,
    quiet: bool = False,
    executor: Optional[ThreadPoolExecutor] = None,
) -> FileReport:
    """Analyze links within an HTML file and perform optional interactive or automated cleaning."""
    report = FileReport(file=html_file)

    if not quiet:
        print(f"\n{BOLD}{CYAN}{'=' * 60}{RESET}")
        print(f"{BOLD}Analyzing: {WHITE}{html_file}{RESET}")
        print(f"{BOLD}{CYAN}{'=' * 60}{RESET}")

    # Step 1: Read and parse HTML preserving encoding
    try:
        html_content, file_encoding = read_html_with_encoding(html_file)
        soup = BeautifulSoup(html_content, "html.parser")
    except Exception as exc:
        print(f"{RED}[!] Error reading '{html_file}': {exc}{RESET}")
        report.error = True
        return report

    file_dir = os.path.dirname(os.path.abspath(html_file)) or "."
    base_href = extract_base_href(soup)
    tag_specs = TAG_ATTRS_ALL if all_tags else TAG_ATTRS_DEFAULT

    # Step 2: Extract candidate links and group by raw URL for deduplication
    url_to_occurrences: Dict[str, List[Tuple[Tag, str]]] = {}
    url_to_resolved: Dict[str, str] = {}
    skipped_local = 0
    total_refs = 0

    for tag_name, attr_name in tag_specs:
        for element in soup.find_all(tag_name, attrs={attr_name: True}):
            if not isinstance(element, Tag):
                continue
            raw_val = element.get(attr_name)
            if not isinstance(raw_val, str):
                continue
            url = raw_val.strip()

            if not url or url.startswith("#"):
                continue

            resolved = resolve_with_base(url, base_href=base_href)
            scheme = urlparse(resolved).scheme.lower()

            if scheme in IGNORED_SCHEMES:
                continue

            if scheme not in ("http", "https") and not checker.check_local:
                skipped_local += 1
                continue

            url_to_occurrences.setdefault(url, []).append((element, attr_name))
            url_to_resolved[url] = resolved
            total_refs += 1

    unique_urls = list(url_to_occurrences.keys())
    total_unique = len(unique_urls)
    report.total = total_refs

    if not quiet:
        if base_href:
            print(f"Document <base href>: {WHITE}{base_href}{RESET}")
        print(f"Total links to check: {WHITE}{total_refs}{RESET} ({total_unique} unique)")
        if skipped_local:
            print(
                f"Local/relative links skipped: {WHITE}{skipped_local}{RESET} "
                "(use --check-local to verify them)"
            )

    if total_unique == 0:
        if not quiet:
            print(f"{GREEN}[OK] No links to verify in this document.{RESET}")
        if auto_action != "check":
            _copy_unchanged_to_output(html_file, custom_output, source_root, quiet, report)
        return report

    if not quiet:
        print(
            f"\n{BLUE}[+] Checking {total_unique} unique link(s) with {workers} parallel workers...{RESET}\n"
        )

    # Step 3: Run concurrent checks on unique URLs
    results_by_url: Dict[str, CheckResult] = {}
    completed_count = 0

    def check_task(url: str) -> Tuple[str, CheckResult]:
        return url, checker.check_url(url, base_dir=file_dir, base_href=base_href)

    def _run_with_executor(pool: ThreadPoolExecutor) -> None:
        nonlocal completed_count
        futures = [pool.submit(check_task, url) for url in unique_urls]
        for future in as_completed(futures):
            url, result = future.result()
            results_by_url[url] = result
            completed_count += 1

            if quiet:
                continue
            if only_broken and result.status not in ("broken", "warning"):
                continue

            progress = f"[{completed_count}/{total_unique}]"
            count = len(url_to_occurrences[url])
            count_note = f" (x{count})" if count > 1 else ""

            if result.status == "ok":
                print(f"{progress} {WHITE}{url}{RESET}{count_note} -> {GREEN}OK ({result.reason}){RESET}")
            elif result.status == "warning":
                print(f"{progress} {WHITE}{url}{RESET}{count_note} -> {YELLOW}WARNING ({result.reason}){RESET}")
            elif result.status == "ignored":
                print(f"{progress} {WHITE}{url}{RESET}{count_note} -> {CYAN}IGNORED ({result.reason}){RESET}")
            else:
                print(f"{progress} {WHITE}{url}{RESET}{count_note} -> {RED}BROKEN ({result.reason}){RESET}")

    if executor is not None:
        _run_with_executor(executor)
    else:
        with ThreadPoolExecutor(max_workers=workers) as local_executor:
            _run_with_executor(local_executor)

    # Collect audit records & broken groups in document order
    broken_entries: List[Tuple[Tag, str, str, str]] = []  # (tag, attr, url, reason)
    broken_by_url: List[Tuple[str, str, List[Tuple[Tag, str]]]] = []

    for url, occurrences in url_to_occurrences.items():
        result = results_by_url[url]
        resolved = url_to_resolved[url]

        for tag, attr in occurrences:
            report.records.append(
                LinkRecord(
                    file=html_file,
                    tag=tag.name,
                    attr=attr,
                    url=url,
                    resolved_url=resolved,
                    status=result.status,
                    reason=result.reason,
                )
            )

        if result.status == "broken":
            report.broken += len(occurrences)
            broken_by_url.append((url, result.reason, occurrences))
            for tag, attr in occurrences:
                broken_entries.append((tag, attr, url, result.reason))
        elif result.status == "warning":
            report.warnings += len(occurrences)
        elif result.status == "ignored":
            report.ignored += len(occurrences)
        else:
            report.working += len(occurrences)

    # Summary
    if not quiet:
        print(f"\n{BOLD}[+] Summary for {os.path.basename(html_file)}:{RESET}")
        print(f"    - Broken links:  {RED if report.broken else GREEN}{report.broken}{RESET}")
        if report.warnings:
            print(f"    - Warnings:      {YELLOW}{report.warnings}{RESET}")
        if report.ignored:
            print(f"    - Ignored links: {CYAN}{report.ignored}{RESET}")
        print(f"    - Working links: {GREEN}{report.working}{RESET}")
    elif report.broken:
        print(f"{RED}[BROKEN] {html_file}: {report.broken} broken link(s){RESET}")

    if not broken_entries:
        if not quiet:
            print(f"{GREEN}[OK] No broken links found. No changes needed.{RESET}")
        if auto_action != "check":
            _copy_unchanged_to_output(html_file, custom_output, source_root, quiet, report)
        return report

    if auto_action == "check":
        if not quiet:
            print(f"{YELLOW}[i] Check-only mode: no files were modified.{RESET}")
        return report

    # Step 4: Handle cleaning action (interactive menu or CLI flag)
    choice = auto_action
    if not choice:
        if not sys.stdin.isatty():
            if not quiet:
                print(
                    f"{YELLOW}[i] Non-interactive input detected without --unwrap/--decompose; "
                    f"skipping modifications.{RESET}"
                )
            _copy_unchanged_to_output(html_file, custom_output, source_root, quiet, report)
            return report

        print("\nCleaning options:")
        print(" 1. Unwrap (remove link tag, keep anchor text) [Recommended]")
        print(" 2. Decompose (delete entire broken tag and its contents)")
        print(" 3. Replace broken URLs interactively")
        print(" n. Do not modify file [Default]")

        try:
            choice = input("\nChoose an option (1/2/3/n) [n]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\n[+] Interrupted. No modifications made to file.")
            _copy_unchanged_to_output(html_file, custom_output, source_root, quiet, report)
            return report

    if choice in ("1", "unwrap", "yes", "y"):
        unwrapped = sum(1 for tag, _, _, _ in broken_entries if _unwrap_tag(tag))
        if not quiet:
            print(f"{GREEN}[+] Cleaned/unwrapped {unwrapped} broken link(s).{RESET}")

    elif choice in ("2", "decompose"):
        removed = 0
        for tag, _, _, _ in broken_entries:
            if tag.parent is not None:
                tag.decompose()
                removed += 1
        if not quiet:
            print(f"{YELLOW}[+] Removed {removed} broken tag(s).{RESET}")

    elif choice in ("3", "replace"):
        for url, reason, occurrences in broken_by_url:
            count_note = f" ({len(occurrences)} occurrences)" if len(occurrences) > 1 else ""
            print(f"\nBroken link: {RED}{url}{RESET} ({reason}){count_note}")
            try:
                new_url = input("Enter replacement URL (Enter to unwrap, 's' to skip): ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n[+] Interrupted. Remaining links left unchanged.")
                break

            if new_url.lower() == "s":
                print(f"{CYAN}-> Skipped.{RESET}")
            elif new_url:
                for tag, attr in occurrences:
                    if tag.parent is not None:
                        tag[attr] = new_url
                print(f"{GREEN}-> Replaced {len(occurrences)} occurrence(s) with: {new_url}{RESET}")
            else:
                for tag, _ in occurrences:
                    _unwrap_tag(tag)
                print(f"{YELLOW}-> Unwrapped {len(occurrences)} occurrence(s).{RESET}")
    else:
        if not quiet:
            print("[+] No modifications made to file.")
        _copy_unchanged_to_output(html_file, custom_output, source_root, quiet, report)
        return report

    # Step 5: Save output file safely
    try:
        output_file = _resolve_output_path(
            html_file=html_file,
            custom_output=custom_output,
            in_place=in_place,
            source_root=source_root,
        )
    except OSError as exc:
        print(f"{RED}[!] Error preparing output path: {exc}{RESET}")
        report.error = True
        return report

    if in_place:
        backup_file = html_file + ".bak"
        try:
            shutil.copy2(html_file, backup_file)
            if not quiet:
                print(f"{CYAN}[i] Backup created at: {backup_file}{RESET}")
        except Exception as exc:
            print(f"{RED}[!] Could not create backup file ({exc}). Aborting in-place overwrite.{RESET}")
            report.error = True
            return report

    try:
        with open(output_file, "w", encoding=file_encoding, errors="replace") as f:
            f.write(str(soup))
        if not quiet:
            print(f"{GREEN}[OK] Saved cleaned document to: {output_file}{RESET}")
    except Exception as exc:
        print(f"{RED}[!] Error writing output file: {exc}{RESET}")
        report.error = True

    return report
