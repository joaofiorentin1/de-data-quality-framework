"""Integration test: runs the full framework (contract + checks engine)
against the repo's real sample data, which has deliberately injected data
quality issues (see scripts/generate_sample_data.py). Asserts that the
framework actually catches each class of injected problem end-to-end.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from dq_framework.config import load_config
from dq_framework.engine import DataQualityEngine
from dq_framework.models import Severity

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIGS_DIR = REPO_ROOT / "configs"

pytestmark = pytest.mark.skipif(
    not (REPO_ROOT / "data" / "raw" / "orders.csv").exists(),
    reason="Sample data not generated. Run: python scripts/generate_sample_data.py",
)


def _run(config_name: str):
    config = load_config(CONFIGS_DIR / config_name)
    return DataQualityEngine(config).run()


def _result(report, check_name: str):
    match = next((r for r in report.results if r.check_name == check_name), None)
    assert match is not None, f"Expected a check named '{check_name}' in the report"
    return match


class TestOrdersDataset:
    def test_gate_fails_overall(self):
        report = _run("orders_checks.yaml")
        assert not report.passed
        assert report.exit_code() == 2

    def test_catches_null_order_id(self):
        report = _run("orders_checks.yaml")
        result = _result(report, "not_null:order_id")
        assert not result.passed
        assert result.failed_rows > 0
        assert result.severity == Severity.CRITICAL

    def test_catches_duplicate_order_id(self):
        report = _run("orders_checks.yaml")
        result = _result(report, "unique:order_id")
        assert not result.passed
        assert result.failed_rows > 0

    def test_catches_orphaned_customer_fk(self):
        report = _run("orders_checks.yaml")
        result = _result(report, "referential_integrity:customer_id")
        assert not result.passed
        assert result.failed_rows > 0

    def test_catches_out_of_range_amount(self):
        report = _run("orders_checks.yaml")
        result = _result(report, "in_range:amount")
        assert not result.passed
        assert result.failed_rows > 0

    def test_catches_invalid_status_values(self):
        report = _run("orders_checks.yaml")
        result = _result(report, "valid_status_values")
        assert not result.passed
        assert result.failed_rows > 0

    def test_catches_stale_data(self):
        report = _run("orders_checks.yaml")
        result = _result(report, "freshness:order_date")
        assert not result.passed

    def test_schema_conformance_passes_for_well_formed_batch(self):
        report = _run("orders_checks.yaml")
        result = _result(report, "schema_conformance")
        assert result.passed


class TestCustomersDataset:
    def test_gate_fails_overall(self):
        report = _run("customers_checks.yaml")
        assert not report.passed
        assert report.exit_code() == 2

    def test_catches_duplicate_customer_id(self):
        report = _run("customers_checks.yaml")
        result = _result(report, "unique:customer_id")
        assert not result.passed
        assert result.failed_rows > 0

    def test_catches_null_email(self):
        report = _run("customers_checks.yaml")
        result = _result(report, "not_null:email")
        assert not result.passed
        assert result.severity == Severity.WARNING

    def test_catches_out_of_range_age(self):
        report = _run("customers_checks.yaml")
        result = _result(report, "in_range:age")
        assert not result.passed
        assert result.failed_rows > 0


class TestSchemaDriftBatch:
    def test_catches_renamed_and_extra_columns(self):
        report = _run("orders_batch2_checks.yaml")
        result = _result(report, "schema_conformance")
        assert not result.passed
        assert report.exit_code() == 2
        issues = {e.get("issue") for e in result.examples}
        assert "missing_column" in issues
        assert "extra_column" in issues
