"""数据源适配器接口。适配器只负责下载并原样返回数据源字段；统一字段在 clean.py 中完成。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

import pandas as pd


@dataclass(frozen=True)
class RawBundle:
    """一次下载得到的原始表。

    键为 kind（bars、dividends 等），值为数据源原样字段（全部为字符串）。
    """

    source: str
    symbol: str
    tables: dict[str, pd.DataFrame]


class SourceAdapter(Protocol):
    name: str

    def fetch(self, symbol: str, start: date, end: date) -> RawBundle: ...

    def list_date(self, symbol: str) -> date | None: ...


def as_text(df: pd.DataFrame) -> pd.DataFrame:
    return df.astype(str).replace({"nan": "", "None": "", "NaT": ""})
