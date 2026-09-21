from __future__ import annotations

import pandas as pd
import pytest
from pydantic import ValidationError

from dq_framework.contracts import (
    ColumnContract,
    DatasetContract,
    check_schema_conformance,
    load_contract,
)

REPO_ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent


def test_load_contract_from_yaml():
    contract = load_contract(REPO_ROOT / "contracts" / "orders.yaml")
    assert contract.dataset == "orders"
    assert "order_id" in contract.column_names
    order_id_col = contract.get_column("order_id")
    assert order_id_col is not None
    assert order_id_col.unique is True
    assert order_id_col.nullable is False


def test_column_contract_rejects_unknown_type():
    with pytest.raises(ValidationError):
        ColumnContract(name="x", type="not_a_real_type")


def test_check_schema_conformance_matching():
    contract = DatasetContract.model_validate(
        {
            "dataset": "t",
            "columns": [
                {"name": "a", "type": "string"},
                {"name": "b", "type": "integer"},
            ],
        }
    )
    df = pd.DataFrame({"a": ["x"], "b": [1]})
    result = check_schema_conformance(df, contract)
    assert result["conforms"]
    assert result["missing_columns"] == []
    assert result["extra_columns"] == []
    assert result["type_mismatches"] == []


def test_check_schema_conformance_detects_drift():
    contract = DatasetContract.model_validate(
        {
            "dataset": "t",
            "columns": [
                {"name": "amount", "type": "float"},
            ],
        }
    )
    # Simulates the classic "renamed column" drift scenario.
    df = pd.DataFrame({"order_amount": [1.0], "discount_code": ["SAVE10"]})
    result = check_schema_conformance(df, contract)
    assert not result["conforms"]
    assert result["missing_columns"] == ["amount"]
    assert set(result["extra_columns"]) == {"order_amount", "discount_code"}
