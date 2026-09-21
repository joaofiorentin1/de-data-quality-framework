"""The DataQualityCheck abstraction and built-in check implementations.

Every check takes a pandas DataFrame (plus optional context, e.g. a
reference dataframe for referential integrity) and returns a structured
CheckResult -- never a bare boolean -- so callers get pass/fail, severity,
affected row counts and concrete failing examples in one place.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any, ClassVar

import pandas as pd

from dq_framework.contracts import DatasetContract, check_schema_conformance
from dq_framework.models import CheckResult, Severity

MAX_EXAMPLES = 5


def _examples_from_mask(
    df: pd.DataFrame, mask: pd.Series, columns: list[str] | None = None
) -> list[dict[str, Any]]:
    """Return up to MAX_EXAMPLES failing rows as plain JSON-serializable dicts."""
    failing = df.loc[mask]
    if columns:
        cols = [c for c in columns if c in failing.columns]
        failing = failing[cols]
    sample = failing.head(MAX_EXAMPLES)
    records = sample.reset_index().to_dict(orient="records")
    # Ensure everything is JSON-serializable (Timestamps, numpy scalars, NaN, etc.)
    return [_jsonable_record(r) for r in records]


def _jsonable_record(record: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in record.items():
        if pd.isna(value) if not isinstance(value, (list, dict)) else False:
            clean[key] = None
        elif isinstance(value, (pd.Timestamp, datetime)):
            clean[key] = value.isoformat()
        elif hasattr(value, "item"):  # numpy scalar
            clean[key] = value.item()
        else:
            clean[key] = value
    return clean


class DataQualityCheck(ABC):
    """Base class for all data quality checks.

    Subclasses implement `run`, which must return a CheckResult -- structured
    data, not a plain bool -- so results can be aggregated, reported on, and
    used for pipeline gating.
    """

    check_type: ClassVar[str] = "base"

    def __init__(
        self,
        *,
        column: str | None = None,
        severity: Severity | str = Severity.WARNING,
        name: str | None = None,
    ) -> None:
        self.column = column
        self.severity = (
            severity if isinstance(severity, Severity) else Severity(severity)
        )
        self.name = name or self._default_name()

    def _default_name(self) -> str:
        return f"{self.check_type}:{self.column}" if self.column else self.check_type

    @abstractmethod
    def run(
        self, df: pd.DataFrame, context: dict[str, Any] | None = None
    ) -> CheckResult:
        """Execute the check against `df` and return a CheckResult."""

    def _result(
        self,
        *,
        passed: bool,
        total_rows: int,
        failed_rows: int,
        message: str,
        examples: list[dict[str, Any]] | None = None,
    ) -> CheckResult:
        return CheckResult(
            check_name=self.name,
            check_type=self.check_type,
            column=self.column,
            severity=self.severity,
            passed=passed,
            total_rows=total_rows,
            failed_rows=failed_rows,
            message=message,
            examples=examples or [],
        )


class NotNullCheck(DataQualityCheck):
    """Fails rows where `column` is null/NaN/None."""

    check_type = "not_null"

    def run(
        self, df: pd.DataFrame, context: dict[str, Any] | None = None
    ) -> CheckResult:
        total = len(df)
        if self.column not in df.columns:
            return self._result(
                passed=False,
                total_rows=total,
                failed_rows=total,
                message=f"Column '{self.column}' is missing from the dataset.",
            )
        mask = df[self.column].isna()
        failed = int(mask.sum())
        passed = failed == 0
        message = (
            f"Column '{self.column}' has no nulls."
            if passed
            else f"Column '{self.column}' has {failed} null value(s) out of {total} rows."
        )
        return self._result(
            passed=passed,
            total_rows=total,
            failed_rows=failed,
            message=message,
            examples=_examples_from_mask(df, mask, [self.column]),
        )


class UniqueCheck(DataQualityCheck):
    """Fails rows whose value in `column` is duplicated elsewhere in the dataset.

    Null values are ignored here (use NotNullCheck to catch those) so this
    check is purely about duplicate *identity*, e.g. duplicate order_id/
    customer_id rows.
    """

    check_type = "unique"

    def run(
        self, df: pd.DataFrame, context: dict[str, Any] | None = None
    ) -> CheckResult:
        total = len(df)
        if self.column not in df.columns:
            return self._result(
                passed=False,
                total_rows=total,
                failed_rows=total,
                message=f"Column '{self.column}' is missing from the dataset.",
            )
        non_null = df[self.column].notna()
        dup_mask = df[self.column].duplicated(keep=False) & non_null
        failed = int(dup_mask.sum())
        passed = failed == 0
        message = (
            f"Column '{self.column}' has no duplicate values."
            if passed
            else f"Column '{self.column}' has {failed} row(s) sharing a duplicated value "
            f"({df.loc[dup_mask, self.column].nunique()} distinct duplicated value(s))."
        )
        return self._result(
            passed=passed,
            total_rows=total,
            failed_rows=failed,
            message=message,
            examples=_examples_from_mask(df, dup_mask, [self.column]),
        )


class InRangeCheck(DataQualityCheck):
    """Fails non-null values in `column` outside of [min_value, max_value]."""

    check_type = "in_range"

    def __init__(
        self,
        *,
        column: str,
        min_value: float | None = None,
        max_value: float | None = None,
        severity: Severity | str = Severity.WARNING,
        name: str | None = None,
    ) -> None:
        self.min_value = min_value
        self.max_value = max_value
        super().__init__(column=column, severity=severity, name=name)

    def run(
        self, df: pd.DataFrame, context: dict[str, Any] | None = None
    ) -> CheckResult:
        total = len(df)
        if self.column not in df.columns:
            return self._result(
                passed=False,
                total_rows=total,
                failed_rows=total,
                message=f"Column '{self.column}' is missing from the dataset.",
            )
        values = pd.to_numeric(df[self.column], errors="coerce")
        not_null = df[self.column].notna()
        below = values < self.min_value if self.min_value is not None else False
        above = values > self.max_value if self.max_value is not None else False
        mask = not_null & (below | above)
        # `below`/`above` may be plain `False`; normalize to a boolean Series aligned with df.
        if not isinstance(mask, pd.Series):
            mask = pd.Series(mask, index=df.index)
        failed = int(mask.sum())
        passed = failed == 0
        bounds = (
            f"[{self.min_value if self.min_value is not None else '-inf'}, "
            f"{self.max_value if self.max_value is not None else '+inf'}]"
        )
        message = (
            f"All non-null values in '{self.column}' are within {bounds}."
            if passed
            else f"{failed} value(s) in '{self.column}' fall outside {bounds}."
        )
        return self._result(
            passed=passed,
            total_rows=total,
            failed_rows=failed,
            message=message,
            examples=_examples_from_mask(df, mask, [self.column]),
        )


class ReferentialIntegrityCheck(DataQualityCheck):
    """Fails rows in `column` whose non-null value has no match in a reference set.

    The reference values can be provided directly (`ref_values`) or looked up
    at run time via `context[context_key]` (a DataFrame), using `ref_column`.
    """

    check_type = "referential_integrity"

    def __init__(
        self,
        *,
        column: str,
        ref_values: set[Any] | None = None,
        ref_dataset: pd.DataFrame | None = None,
        ref_column: str | None = None,
        context_key: str | None = None,
        severity: Severity | str = Severity.CRITICAL,
        name: str | None = None,
    ) -> None:
        self.ref_values = ref_values
        self.ref_dataset = ref_dataset
        self.ref_column = ref_column or column
        self.context_key = context_key
        super().__init__(column=column, severity=severity, name=name)

    def _resolve_ref_values(self, context: dict[str, Any] | None) -> set[Any]:
        if self.ref_values is not None:
            return self.ref_values
        ref_df = self.ref_dataset
        if ref_df is None and self.context_key and context:
            ref_df = context.get(self.context_key)
        if ref_df is None:
            raise ValueError(
                f"ReferentialIntegrityCheck for '{self.column}' has no reference data "
                "(pass ref_values, ref_dataset, or context_key)."
            )
        return set(ref_df[self.ref_column].dropna().unique())

    def run(
        self, df: pd.DataFrame, context: dict[str, Any] | None = None
    ) -> CheckResult:
        total = len(df)
        if self.column not in df.columns:
            return self._result(
                passed=False,
                total_rows=total,
                failed_rows=total,
                message=f"Column '{self.column}' is missing from the dataset.",
            )
        ref_values = self._resolve_ref_values(context)
        not_null = df[self.column].notna()
        mask = not_null & ~df[self.column].isin(ref_values)
        failed = int(mask.sum())
        passed = failed == 0
        message = (
            f"All non-null values in '{self.column}' exist in the reference/allowed set."
            if passed
            else f"{failed} value(s) in '{self.column}' have no match in the reference/allowed "
            f"set (orphaned foreign keys or invalid categorical values)."
        )
        return self._result(
            passed=passed,
            total_rows=total,
            failed_rows=failed,
            message=message,
            examples=_examples_from_mask(df, mask, [self.column]),
        )


class FreshnessCheck(DataQualityCheck):
    """Fails if the most recent timestamp in `column` is older than `max_age_hours`."""

    check_type = "freshness"

    def __init__(
        self,
        *,
        column: str,
        max_age_hours: float,
        reference_time: datetime | None = None,
        severity: Severity | str = Severity.WARNING,
        name: str | None = None,
    ) -> None:
        self.max_age_hours = max_age_hours
        self.reference_time = reference_time
        super().__init__(column=column, severity=severity, name=name)

    def run(
        self, df: pd.DataFrame, context: dict[str, Any] | None = None
    ) -> CheckResult:
        total = len(df)
        if self.column not in df.columns:
            return self._result(
                passed=False,
                total_rows=total,
                failed_rows=total,
                message=f"Column '{self.column}' is missing from the dataset.",
            )
        if total == 0:
            return self._result(
                passed=False,
                total_rows=0,
                failed_rows=0,
                message=f"Dataset is empty; freshness of '{self.column}' cannot be verified.",
            )
        parsed = pd.to_datetime(df[self.column], errors="coerce", utc=True)
        latest = parsed.max()
        now = self.reference_time or datetime.now(timezone.utc)
        if pd.isna(latest):
            return self._result(
                passed=False,
                total_rows=total,
                failed_rows=total,
                message=f"Could not parse any timestamps in '{self.column}'.",
            )
        if latest.tzinfo is None:
            latest = latest.tz_localize(timezone.utc)
        age = now - latest.to_pydatetime()
        max_age = timedelta(hours=self.max_age_hours)
        passed = age <= max_age
        message = (
            f"Most recent value in '{self.column}' is {age} old (within {self.max_age_hours}h)."
            if passed
            else f"Most recent value in '{self.column}' is {age} old, "
            f"exceeding the {self.max_age_hours}h freshness SLA (stale/late-arriving data)."
        )
        return self._result(
            passed=passed,
            total_rows=total,
            failed_rows=0 if passed else total,
            message=message,
            examples=(
                []
                if passed
                else [{"latest_value": latest.isoformat(), "age": str(age)}]
            ),
        )


class RowCountWithinBoundsCheck(DataQualityCheck):
    """Fails if the dataset's row count falls outside [min_rows, max_rows]."""

    check_type = "row_count_within_bounds"

    def __init__(
        self,
        *,
        min_rows: int | None = None,
        max_rows: int | None = None,
        severity: Severity | str = Severity.WARNING,
        name: str | None = None,
    ) -> None:
        self.min_rows = min_rows
        self.max_rows = max_rows
        super().__init__(column=None, severity=severity, name=name)

    def run(
        self, df: pd.DataFrame, context: dict[str, Any] | None = None
    ) -> CheckResult:
        total = len(df)
        too_few = self.min_rows is not None and total < self.min_rows
        too_many = self.max_rows is not None and total > self.max_rows
        passed = not (too_few or too_many)
        bounds = (
            f"[{self.min_rows if self.min_rows is not None else 0}, "
            f"{self.max_rows if self.max_rows is not None else 'inf'}]"
        )
        message = (
            f"Row count {total} is within expected bounds {bounds}."
            if passed
            else f"Row count {total} is outside expected bounds {bounds}."
        )
        return self._result(
            passed=passed,
            total_rows=total,
            failed_rows=0 if passed else total,
            message=message,
        )


class SchemaConformanceCheck(DataQualityCheck):
    """Validates a dataframe's schema against a DatasetContract.

    This is where explicit schema drift detection lives: missing columns,
    unexpected extra columns (e.g. a renamed or newly-added field in a later
    batch), and type mismatches are all reported here rather than surfacing
    as confusing downstream failures in row-level checks.
    """

    check_type = "schema_conformance"

    def __init__(
        self,
        *,
        contract: DatasetContract,
        severity: Severity | str = Severity.CRITICAL,
        name: str | None = None,
    ) -> None:
        self.contract = contract
        super().__init__(
            column=None, severity=severity, name=name or "schema_conformance"
        )

    def run(
        self, df: pd.DataFrame, context: dict[str, Any] | None = None
    ) -> CheckResult:
        total = len(df)
        result = check_schema_conformance(df, self.contract)
        passed = result["conforms"]
        issues = []
        if result["missing_columns"]:
            issues.append(f"missing columns: {result['missing_columns']}")
        if result["extra_columns"]:
            issues.append(f"unexpected/drifted columns: {result['extra_columns']}")
        if result["type_mismatches"]:
            issues.append(f"type mismatches: {result['type_mismatches']}")
        message = (
            f"Dataset conforms to contract '{self.contract.dataset}' v{self.contract.version}."
            if passed
            else f"Dataset does NOT conform to contract '{self.contract.dataset}' "
            f"v{self.contract.version}: " + "; ".join(issues)
        )
        examples = []
        for col in result["missing_columns"]:
            examples.append({"issue": "missing_column", "column": col})
        for col in result["extra_columns"]:
            examples.append({"issue": "extra_column", "column": col})
        for mismatch in result["type_mismatches"]:
            examples.append({"issue": "type_mismatch", **mismatch})
        return self._result(
            passed=passed,
            total_rows=total,
            failed_rows=0 if passed else total,
            message=message,
            examples=examples[:MAX_EXAMPLES],
        )


#: Registry mapping config `type` strings to check classes, used by the engine
#: to build checks declaratively from YAML config.
CHECK_REGISTRY: dict[str, type[DataQualityCheck]] = {
    NotNullCheck.check_type: NotNullCheck,
    UniqueCheck.check_type: UniqueCheck,
    InRangeCheck.check_type: InRangeCheck,
    ReferentialIntegrityCheck.check_type: ReferentialIntegrityCheck,
    FreshnessCheck.check_type: FreshnessCheck,
    RowCountWithinBoundsCheck.check_type: RowCountWithinBoundsCheck,
    SchemaConformanceCheck.check_type: SchemaConformanceCheck,
}
