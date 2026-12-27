"""Export audit reports in JSON, CSV, or Markdown format."""

from __future__ import annotations

import csv
import json
import os
from dataclasses import asdict
from typing import Optional, Sequence

from .i18n import t
from .processor import FileReport

SUPPORTED_FORMATS = ("json", "csv", "md")


def infer_report_format(output_path: str, explicit_format: Optional[str] = None) -> str:
    """Resolve report format from explicit flag or file extension."""
    if explicit_format:
        fmt = explicit_format.lower().strip()
        if fmt == "markdown":
            fmt = "md"
        if fmt not in SUPPORTED_FORMATS:
            raise ValueError(f"Unsupported report format: {explicit_format}")
        return fmt

    ext = os.path.splitext(output_path)[1].lower().lstrip(".")
    if ext == "markdown":
        return "md"
    if ext in SUPPORTED_FORMATS:
        return ext
    return "json"


def _md_escape(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").replace("\r", "")


def write_report(
    reports: Sequence[FileReport],
    output_path: str,
    fmt: Optional[str] = None,
) -> str:
    """Write aggregated link check results to disk and return the resolved format."""
    resolved_fmt = infer_report_format(output_path, explicit_format=fmt)
    parent = os.path.dirname(os.path.abspath(output_path))
    if parent:
        os.makedirs(parent, exist_ok=True)

    total_links = sum(r.total for r in reports)
    total_broken = sum(r.broken for r in reports)
    total_warnings = sum(r.warnings for r in reports)
    total_working = sum(r.working for r in reports)
    total_ignored = sum(r.ignored for r in reports)

    if resolved_fmt == "json":
        payload = {
            "summary": {
                "files": len(reports),
                "total_links": total_links,
                "broken": total_broken,
                "warnings": total_warnings,
                "working": total_working,
                "ignored": total_ignored,
            },
            "files": [
                {
                    "file": r.file,
                    "total": r.total,
                    "broken": r.broken,
                    "warnings": r.warnings,
                    "working": r.working,
                    "ignored": r.ignored,
                    "error": r.error,
                    "error_kind": r.error_kind,
                    "links": [asdict(rec) for rec in r.records],
                }
                for r in reports
            ],
        }
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)

    elif resolved_fmt == "csv":
        fieldnames = ["file", "tag", "attr", "url", "resolved_url", "status", "reason"]
        with open(output_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in reports:
                for rec in r.records:
                    writer.writerow(asdict(rec))

    elif resolved_fmt == "md":
        lines = [
            t("md.title"),
            "",
            t("md.summary"),
            "",
            t("md.metric_header"),
            "| --- | ---: |",
            f"| {t('md.files')} | {len(reports)} |",
            f"| {t('md.total')} | {total_links} |",
            f"| {t('md.working')} | {total_working} |",
            f"| {t('md.broken')} | {total_broken} |",
            f"| {t('md.warnings')} | {total_warnings} |",
            f"| {t('md.ignored')} | {total_ignored} |",
            "",
        ]

        issues = [
            rec
            for r in reports
            for rec in r.records
            if rec.status in ("broken", "warning")
        ]
        if issues:
            lines.extend([
                t("md.issues"),
                "",
                t("md.issues_header"),
                "| --- | --- | --- | --- | --- |",
            ])
            for rec in issues:
                lines.append(
                    f"| {_md_escape(rec.file)} | `<{rec.tag} {rec.attr}>` | "
                    f"`{_md_escape(rec.url)}` | **{rec.status.upper()}** | {_md_escape(rec.reason)} |"
                )
            lines.append("")
        else:
            lines.append(t("md.healthy") + "\n")

        with open(output_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

    return resolved_fmt
