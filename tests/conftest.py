from pathlib import Path

import pandas as pd
import pytest

from backend.data.repository import SymbolData

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def read_table(name: str, kind: str, date_cols: tuple[str, ...]) -> pd.DataFrame:
    """读 tests/fixtures/{name}_{kind}.csv；文件不存在时返回空表。"""
    path = FIXTURES / f"{name}_{kind}.csv"
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path)
    for col in date_cols:
        if col in df:
            df[col] = pd.to_datetime(df[col]).dt.date
    return df


def load_fixture(name: str, symbol: str) -> SymbolData:
    def read(kind: str) -> pd.DataFrame | None:
        path = FIXTURES / f"{name}_{kind}.csv"
        if not path.exists():
            return None
        df = pd.read_csv(path)
        for col in ("date", "ex_date", "downloaded_at"):
            if col in df.columns:
                df[col] = pd.to_datetime(df[col]).dt.date
        return df

    return SymbolData(symbol, read("bars"), read("actions"), read("valuation"))


@pytest.fixture
def fixture_data():
    return load_fixture
