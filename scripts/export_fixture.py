"""从 data/clean 截取一段清洗后的数据作为测试夹具。

写入 tests/fixtures/{name}_bars.csv、{name}_actions.csv。

用法：uv run python -m scripts.export_fixture 600519.SH 2024-06-12 2024-06-26 cn_600519_2024_06
"""

import sys
from datetime import date
from pathlib import Path

from backend.config import get_config
from backend.data.repository import Repository

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def export(symbol: str, start: str, end: str, name: str) -> None:
    market = get_config().universe.get(symbol).market
    data = Repository().load(symbol, market)
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    bars = data._bars[(data._bars["date"] >= s) & (data._bars["date"] <= e)]
    bars.to_csv(FIXTURES / f"{name}_bars.csv", index=False, lineterminator="\n")
    acts = data._actions
    if not acts.empty:
        acts = acts[(acts["ex_date"] >= s) & (acts["ex_date"] <= e)]
    acts.to_csv(FIXTURES / f"{name}_actions.csv", index=False, lineterminator="\n")
    if data._valuation is not None:
        val = data._valuation[(data._valuation["date"] >= s) & (data._valuation["date"] <= e)]
        val.to_csv(FIXTURES / f"{name}_valuation.csv", index=False, lineterminator="\n")
    print(name, len(bars), "bars", len(acts), "actions")


if __name__ == "__main__":
    args = sys.argv[1:]
    for i in range(0, len(args), 4):
        export(*args[i : i + 4])
