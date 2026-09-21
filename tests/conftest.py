from __future__ import annotations

import pandas as pd
import pytest


@pytest.fixture
def empty_df() -> pd.DataFrame:
    return pd.DataFrame(
        {"id": pd.Series(dtype="object"), "value": pd.Series(dtype="float")}
    )


@pytest.fixture
def all_null_df() -> pd.DataFrame:
    return pd.DataFrame({"id": [1, 2, 3], "value": [None, None, None]})
