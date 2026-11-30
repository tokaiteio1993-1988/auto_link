"""auto_link: Fast, multi-threaded broken link checker, auditor, and cleaner for HTML documents."""

from __future__ import annotations

__version__ = "2.0.0"

from .checker import CheckResult, LinkChecker
from .processor import FileReport, LinkRecord, collect_html_files, process_html_file
from .reporters import infer_report_format, write_report
from .updater import self_update

__all__ = [
    "__version__",
    "CheckResult",
    "FileReport",
    "LinkChecker",
    "LinkRecord",
    "collect_html_files",
    "infer_report_format",
    "process_html_file",
    "self_update",
    "write_report",
]
