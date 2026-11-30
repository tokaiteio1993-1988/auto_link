"""Unit tests for auto_link.reporters."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from auto_link.processor import FileReport, LinkRecord
from auto_link.reporters import infer_report_format, write_report


def _sample_reports() -> list[FileReport]:
    return [
        FileReport(
            file="index.html",
            total=2,
            broken=1,
            warnings=0,
            working=1,
            ignored=0,
            records=[
                LinkRecord("index.html", "a", "href", "https://ok.test", "https://ok.test", "ok", "HTTP 200"),
                LinkRecord("index.html", "a", "href", "https://bad.test|pipe", "https://bad.test|pipe", "broken", "HTTP 404"),
            ],
        )
    ]


def test_infer_report_format() -> None:
    assert infer_report_format("out.json") == "json"
    assert infer_report_format("out.csv") == "csv"
    assert infer_report_format("out.md") == "md"
    assert infer_report_format("out.markdown") == "md"
    assert infer_report_format("out.txt", explicit_format="csv") == "csv"


def test_write_json_csv_markdown_reports(tmp_path: Path) -> None:
    reports = _sample_reports()

    json_path = tmp_path / "report.json"
    assert write_report(reports, str(json_path)) == "json"
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["summary"]["broken"] == 1
    assert data["summary"]["working"] == 1
    assert len(data["files"][0]["links"]) == 2

    csv_path = tmp_path / "report.csv"
    assert write_report(reports, str(csv_path)) == "csv"
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    assert rows[1]["status"] == "broken"

    md_path = tmp_path / "report.md"
    assert write_report(reports, str(md_path)) == "md"
    md_text = md_path.read_text(encoding="utf-8")
    assert "# auto_link Audit Report" in md_text
    assert "| Broken | 1 |" in md_text
    assert r"https://bad.test\|pipe" in md_text
