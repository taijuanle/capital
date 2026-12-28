"""从数据源截取一小段真实数据作为测试夹具，写入 tests/fixtures/{name}_{kind}.csv。

用法：uv run python scripts/make_fixture.py NVDA 2024-06-05 2024-06-13 nvda_2024_06
"""

import sys
from datetime import date
from pathlib import Path

from backend.config import get_config
from backend.data.update import primary_source

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def main(symbol: str, start: str, end: str, name: str) -> None:
    cfg = get_config()
    source = primary_source(cfg.universe.get(symbol), cfg)
    bundle = source.fetch(symbol, date.fromisoformat(start), date.fromisoformat(end))
    for kind, df in bundle.tables.items():
        path = FIXTURES / f"{name}_{kind}.csv"
        df.to_csv(path, index=False, encoding="utf-8", lineterminator="\n")
        print(path.name, len(df))


if __name__ == "__main__":
    main(*sys.argv[1:5])
