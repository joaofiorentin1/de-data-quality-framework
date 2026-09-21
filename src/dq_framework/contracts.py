"""Data contracts: declarative, versioned schema definitions per dataset.

A contract is the source of truth for what a dataset is *supposed* to look
like (columns, types, nullability, uniqueness, allowed values). Incoming data
is validated against it, which is how the framework catches schema drift
(missing/extra/renamed columns, type changes) explicitly and separately from
row-level data quality checks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import pandas as pd
import yaml
from pydantic import BaseModel, Field

ContractType = Literal["string", "integer", "float", "boolean", "date", "datetime"]

# Maps contract logical types to the pandas/numpy dtype "kinds" that satisfy them.
# (dtype.kind: 'O' object/string, 'i' int, 'u' uint, 'f' float, 'b' bool,
#  'M' datetime64)
_COMPATIBLE_KINDS: dict[str, set[str]] = {
    "string": {"O"},
    "integer": {"i", "u"},
    "float": {"f", "i", "u"},
    "boolean": {"b"},
    "date": {"O", "M"},
    "datetime": {"O", "M"},
}


class ColumnContract(BaseModel):
    """The expected shape of a single column."""

    name: str
    type: ContractType
    nullable: bool = True
    unique: bool = False
    allowed_values: list[Any] | None = None
    description: str | None = None


class DatasetContract(BaseModel):
    """The expected shape of an entire dataset."""

    dataset: str
    version: int = 1
    columns: list[ColumnContract] = Field(default_factory=list)

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]

    def get_column(self, name: str) -> ColumnContract | None:
        return next((c for c in self.columns if c.name == name), None)


def load_contract(path: str | Path) -> DatasetContract:
    """Load and validate a YAML contract file into a DatasetContract."""
    path = Path(path)
    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return DatasetContract.model_validate(raw)


def _is_type_compatible(dtype: Any, contract_type: ContractType) -> bool:
    kind = dtype.kind
    return kind in _COMPATIBLE_KINDS.get(contract_type, set())


def check_schema_conformance(
    df: pd.DataFrame, contract: DatasetContract
) -> dict[str, Any]:
    """Compare a dataframe's actual schema against a contract.

    Returns a dict describing missing columns, extra (drifted-in) columns,
    and columns whose dtype does not match the contract's declared type.
    This is intentionally a plain dict (rather than a CheckResult) so it can
    be reused both as a standalone drift report and wrapped by the
    SchemaConformanceCheck in checks.py.
    """
    actual_columns = list(df.columns)
    expected_columns = contract.column_names

    missing_columns = [c for c in expected_columns if c not in actual_columns]
    extra_columns = [c for c in actual_columns if c not in expected_columns]

    type_mismatches: list[dict[str, str]] = []
    for col_contract in contract.columns:
        if col_contract.name not in actual_columns:
            continue
        dtype = df[col_contract.name].dtype
        if not _is_type_compatible(dtype, col_contract.type):
            type_mismatches.append(
                {
                    "column": col_contract.name,
                    "expected_type": col_contract.type,
                    "actual_dtype": str(dtype),
                }
            )

    conforms = not missing_columns and not extra_columns and not type_mismatches

    return {
        "conforms": conforms,
        "missing_columns": missing_columns,
        "extra_columns": extra_columns,
        "type_mismatches": type_mismatches,
    }
