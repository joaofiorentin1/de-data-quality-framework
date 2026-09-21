from __future__ import annotations

import json

from dq_framework.models import CheckResult, DatasetReport, Severity
from dq_framework.report import to_html, to_json, to_markdown, write_reports


def _sample_report() -> DatasetReport:
    report = DatasetReport(
        dataset="widgets", source="widgets.csv", row_count=10, column_count=2
    )
    report.results = [
        CheckResult(
            check_name="not_null:id",
            check_type="not_null",
            column="id",
            severity=Severity.CRITICAL,
            passed=True,
            total_rows=10,
            failed_rows=0,
            message="ok",
        ),
        CheckResult(
            check_name="unique:id",
            check_type="unique",
            column="id",
            severity=Severity.CRITICAL,
            passed=False,
            total_rows=10,
            failed_rows=2,
            message="2 duplicates",
            examples=[{"id": "x"}],
        ),
    ]
    return report


def test_to_json_round_trips():
    report = _sample_report()
    payload = json.loads(to_json(report))
    assert payload["dataset"] == "widgets"
    assert payload["summary"]["critical_failures"] == 1
    assert payload["summary"]["exit_code"] == 2
    assert len(payload["results"]) == 2


def test_to_markdown_contains_key_sections():
    md = to_markdown(_sample_report())
    assert "# Data Quality Report: `widgets`" in md
    assert "unique:id" in md
    assert "Sample Failing Rows" in md


def test_to_html_renders_without_error():
    html = to_html(_sample_report())
    assert "<html" in html
    assert "widgets" in html


def test_write_reports_creates_all_three_files(tmp_path):
    paths = write_reports(_sample_report(), tmp_path / "out")
    assert paths["json"].exists()
    assert paths["markdown"].exists()
    assert paths["html"].exists()
    assert json.loads(paths["json"].read_text())["dataset"] == "widgets"
