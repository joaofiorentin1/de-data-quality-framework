"""Orchestrates contract validation + row-level checks for a single dataset.

This is the piece that turns a declarative YAML config into: load data ->
validate schema against contract -> run configured checks -> aggregate into
a DatasetReport. It is intentionally the only place that knows how to wire
CheckSpec params (from YAML) into concrete DataQualityCheck instances.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from dq_framework.checks import (
    CHECK_REGISTRY,
    DataQualityCheck,
    RowCountWithinBoundsCheck,
    SchemaConformanceCheck,
)
from dq_framework.config import CheckSpec, ValidationConfig
from dq_framework.contracts import load_contract
from dq_framework.data_loader import load_csv
from dq_framework.models import DatasetReport, Severity

# Per-check-type parameter aliasing: maps a YAML key to the constructor kwarg
# it should populate, for checks whose YAML shape differs from Python's.
_PARAM_ALIASES: dict[str, dict[str, str]] = {
    "in_range": {"min": "min_value", "max": "max_value"},
}


def _build_check(spec: CheckSpec, *, config: ValidationConfig) -> DataQualityCheck:
    check_cls = CHECK_REGISTRY.get(spec.type)
    if check_cls is None:
        raise ValueError(
            f"Unknown check type '{spec.type}'. Available: {sorted(CHECK_REGISTRY)}"
        )

    params: dict[str, Any] = dict(spec.params)
    aliases = _PARAM_ALIASES.get(spec.type, {})
    for yaml_key, ctor_key in aliases.items():
        if yaml_key in params:
            params[ctor_key] = params.pop(yaml_key)

    if spec.type == "referential_integrity":
        ref_source = params.pop("ref_source", None)
        if ref_source:
            ref_path = config.resolve_path(ref_source)
            params["ref_dataset"] = load_csv(ref_path)

    if "severity" in params and not isinstance(params["severity"], Severity):
        params["severity"] = Severity(params["severity"])

    return check_cls(**params)


class DataQualityEngine:
    """Runs a full validation pass (contract + checks) for one dataset config."""

    def __init__(self, config: ValidationConfig) -> None:
        self.config = config

    def run(self) -> DatasetReport:
        source_path = self.config.resolve_path(self.config.source)
        df: pd.DataFrame = load_csv(source_path)

        report = DatasetReport(
            dataset=self.config.dataset,
            source=str(source_path),
            row_count=len(df),
            column_count=len(df.columns),
        )

        context: dict[str, Any] = {}

        if self.config.contract:
            contract_path = self.config.resolve_path(self.config.contract)
            contract = load_contract(contract_path)
            schema_check = SchemaConformanceCheck(
                contract=contract, severity=Severity.CRITICAL
            )
            report.results.append(schema_check.run(df, context=context))

        if self.config.row_count_bounds:
            bounds = self.config.row_count_bounds
            rc_check = RowCountWithinBoundsCheck(
                min_rows=bounds.get("min"),
                max_rows=bounds.get("max"),
                severity=Severity(bounds.get("severity", "warning")),
            )
            report.results.append(rc_check.run(df, context=context))

        for spec in self.config.checks:
            check = _build_check(spec, config=self.config)
            report.results.append(check.run(df, context=context))

        return report
