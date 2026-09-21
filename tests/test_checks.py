from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import pytest

from dq_framework.checks import (
    FreshnessCheck,
    InRangeCheck,
    NotNullCheck,
    ReferentialIntegrityCheck,
    RowCountWithinBoundsCheck,
    SchemaConformanceCheck,
    UniqueCheck,
)
from dq_framework.contracts import DatasetContract
from dq_framework.models import Severity

# --------------------------------------------------------------------------
# NotNullCheck
# --------------------------------------------------------------------------


def test_not_null_passes_when_no_nulls():
    df = pd.DataFrame({"id": [1, 2, 3]})
    result = NotNullCheck(column="id").run(df)
    assert result.passed
    assert result.failed_rows == 0
    assert result.total_rows == 3


def test_not_null_fails_and_reports_examples():
    df = pd.DataFrame({"id": [1, None, 3, None]})
    result = NotNullCheck(column="id", severity=Severity.CRITICAL).run(df)
    assert not result.passed
    assert result.failed_rows == 2
    assert result.severity == Severity.CRITICAL
    assert len(result.examples) == 2


def test_not_null_on_empty_dataset_passes(empty_df):
    result = NotNullCheck(column="id").run(empty_df)
    assert result.passed
    assert result.total_rows == 0
    assert result.failed_rows == 0


def test_not_null_on_all_null_column_fails_completely(all_null_df):
    result = NotNullCheck(column="value").run(all_null_df)
    assert not result.passed
    assert result.failed_rows == 3
    assert result.total_rows == 3
    assert result.failure_rate == 1.0


def test_not_null_missing_column_fails():
    df = pd.DataFrame({"id": [1, 2]})
    result = NotNullCheck(column="does_not_exist").run(df)
    assert not result.passed
    assert result.failed_rows == 2


# --------------------------------------------------------------------------
# UniqueCheck
# --------------------------------------------------------------------------


def test_unique_passes_with_distinct_values():
    df = pd.DataFrame({"id": [1, 2, 3]})
    result = UniqueCheck(column="id").run(df)
    assert result.passed
    assert result.failed_rows == 0


def test_unique_fails_on_duplicates():
    df = pd.DataFrame({"id": [1, 2, 2, 3, 3, 3]})
    result = UniqueCheck(column="id").run(df)
    assert not result.passed
    # rows 2,2 (2) + 3,3,3 (3) = 5 rows involved in a duplicate
    assert result.failed_rows == 5


def test_unique_ignores_nulls():
    df = pd.DataFrame({"id": [1, None, None, 2]})
    result = UniqueCheck(column="id").run(df)
    assert result.passed  # nulls are NotNullCheck's job, not UniqueCheck's


def test_unique_on_empty_dataset_passes(empty_df):
    result = UniqueCheck(column="id").run(empty_df)
    assert result.passed


# --------------------------------------------------------------------------
# InRangeCheck
# --------------------------------------------------------------------------


def test_in_range_passes_within_bounds():
    df = pd.DataFrame({"age": [18, 40, 65]})
    result = InRangeCheck(column="age", min_value=0, max_value=110).run(df)
    assert result.passed


def test_in_range_fails_outside_bounds():
    df = pd.DataFrame({"age": [-5, 40, 999]})
    result = InRangeCheck(column="age", min_value=0, max_value=110).run(df)
    assert not result.passed
    assert result.failed_rows == 2


def test_in_range_ignores_nulls():
    df = pd.DataFrame({"age": [None, 40, None]})
    result = InRangeCheck(column="age", min_value=0, max_value=110).run(df)
    assert result.passed


def test_in_range_only_min_bound():
    df = pd.DataFrame({"amount": [-1, 0, 100]})
    result = InRangeCheck(column="amount", min_value=0).run(df)
    assert not result.passed
    assert result.failed_rows == 1


def test_in_range_on_empty_dataset_passes(empty_df):
    result = InRangeCheck(column="value", min_value=0, max_value=10).run(empty_df)
    assert result.passed


# --------------------------------------------------------------------------
# ReferentialIntegrityCheck
# --------------------------------------------------------------------------


def test_referential_integrity_passes_with_valid_fk():
    df = pd.DataFrame({"customer_id": ["a", "b"]})
    result = ReferentialIntegrityCheck(
        column="customer_id", ref_values={"a", "b", "c"}
    ).run(df)
    assert result.passed


def test_referential_integrity_fails_on_orphaned_fk():
    df = pd.DataFrame({"customer_id": ["a", "zzz"]})
    result = ReferentialIntegrityCheck(column="customer_id", ref_values={"a", "b"}).run(
        df
    )
    assert not result.passed
    assert result.failed_rows == 1


def test_referential_integrity_via_ref_dataset():
    df = pd.DataFrame({"customer_id": ["a", "orphan"]})
    ref_df = pd.DataFrame({"customer_id": ["a", "b", "c"]})
    result = ReferentialIntegrityCheck(
        column="customer_id", ref_dataset=ref_df, ref_column="customer_id"
    ).run(df)
    assert not result.passed
    assert result.failed_rows == 1


def test_referential_integrity_reused_for_categorical_validity():
    """Demonstrates reusing ReferentialIntegrityCheck for allowed-values validation."""
    df = pd.DataFrame({"status": ["pending", "shipped", "not_a_status"]})
    result = ReferentialIntegrityCheck(
        column="status", ref_values={"pending", "shipped", "delivered"}
    ).run(df)
    assert not result.passed
    assert result.failed_rows == 1


def test_referential_integrity_raises_without_reference_data():
    df = pd.DataFrame({"customer_id": ["a"]})
    with pytest.raises(ValueError):
        ReferentialIntegrityCheck(column="customer_id").run(df)


# --------------------------------------------------------------------------
# FreshnessCheck
# --------------------------------------------------------------------------


def test_freshness_passes_when_recent():
    now = datetime(2026, 1, 10, tzinfo=timezone.utc)
    df = pd.DataFrame({"order_date": ["2026-01-09", "2026-01-10"]})
    result = FreshnessCheck(
        column="order_date", max_age_hours=48, reference_time=now
    ).run(df)
    assert result.passed


def test_freshness_fails_when_stale():
    now = datetime(2026, 1, 10, tzinfo=timezone.utc)
    df = pd.DataFrame({"order_date": ["2025-12-01", "2025-12-15"]})
    result = FreshnessCheck(
        column="order_date", max_age_hours=48, reference_time=now
    ).run(df)
    assert not result.passed
    assert result.failed_rows == result.total_rows


def test_freshness_on_empty_dataset_fails(empty_df):
    result = FreshnessCheck(column="id", max_age_hours=24).run(empty_df)
    assert not result.passed


# --------------------------------------------------------------------------
# RowCountWithinBoundsCheck
# --------------------------------------------------------------------------


def test_row_count_within_bounds_passes():
    df = pd.DataFrame({"id": range(50)})
    result = RowCountWithinBoundsCheck(min_rows=10, max_rows=100).run(df)
    assert result.passed


def test_row_count_within_bounds_fails_too_few():
    df = pd.DataFrame({"id": range(2)})
    result = RowCountWithinBoundsCheck(min_rows=10, max_rows=100).run(df)
    assert not result.passed


def test_row_count_within_bounds_fails_too_many():
    df = pd.DataFrame({"id": range(200)})
    result = RowCountWithinBoundsCheck(min_rows=10, max_rows=100).run(df)
    assert not result.passed


def test_row_count_on_empty_dataset(empty_df):
    result = RowCountWithinBoundsCheck(min_rows=1, max_rows=100).run(empty_df)
    assert not result.passed


# --------------------------------------------------------------------------
# SchemaConformanceCheck
# --------------------------------------------------------------------------


def _simple_contract() -> DatasetContract:
    return DatasetContract.model_validate(
        {
            "dataset": "widgets",
            "version": 1,
            "columns": [
                {"name": "id", "type": "string", "nullable": False, "unique": True},
                {"name": "price", "type": "float", "nullable": False},
            ],
        }
    )


def test_schema_conformance_passes_for_matching_schema():
    df = pd.DataFrame({"id": ["a", "b"], "price": [1.0, 2.0]})
    result = SchemaConformanceCheck(contract=_simple_contract()).run(df)
    assert result.passed


def test_schema_conformance_fails_on_missing_column():
    df = pd.DataFrame({"id": ["a", "b"]})
    result = SchemaConformanceCheck(contract=_simple_contract()).run(df)
    assert not result.passed
    assert any(e.get("issue") == "missing_column" for e in result.examples)


def test_schema_conformance_fails_on_drifted_extra_column():
    df = pd.DataFrame({"id": ["a"], "price": [1.0], "new_field": ["x"]})
    result = SchemaConformanceCheck(contract=_simple_contract()).run(df)
    assert not result.passed
    assert any(e.get("issue") == "extra_column" for e in result.examples)


def test_schema_conformance_fails_on_type_mismatch():
    df = pd.DataFrame({"id": ["a"], "price": ["not-a-number"]})
    result = SchemaConformanceCheck(contract=_simple_contract()).run(df)
    assert not result.passed
    assert any(e.get("issue") == "type_mismatch" for e in result.examples)
