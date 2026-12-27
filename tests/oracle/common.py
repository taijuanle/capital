"""对拍公用：读取导出的用例，按 docs/rules/cn-trading-rules.md 独立计算费用和涨跌停价。

这里不引用主程序；规则按文档重新写一遍，和引擎的实现互为对照。
"""

from __future__ import annotations

import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

CASES_DIR = Path(__file__).resolve().parent / "cases"
CENT = Decimal("0.01")


def cent(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def load_cases(prefix: str = "cn_") -> list[dict]:
    files = sorted(CASES_DIR.glob(f"{prefix}*.json"))
    return [json.loads(f.read_text(encoding="utf-8")) for f in files]


def fee_rates(schedule: list[dict], day: date) -> dict:
    """按生效日期分段，后一段未写的字段沿用前一段。"""
    rates: dict = {}
    for seg in schedule:
        if date.fromisoformat(seg["from"]) > day:
            break
        rates.update({k: v for k, v in seg.items() if k != "from" and v is not None})
    return rates


def cn_fees(schedule: list[dict], side: str, price: Decimal, qty: int, day: date) -> dict:
    r = fee_rates(schedule, day)
    amount = price * qty
    commission = cent(
        max(amount * Decimal(str(r["commission_rate"])), Decimal(str(r["commission_min"])))
    )
    stamp = cent(amount * Decimal(str(r["stamp_tax_sell"]))) if side == "SELL" else Decimal(0)
    transfer = cent(amount * Decimal(str(r["transfer_fee_rate"])))
    return {
        "commission": commission,
        "stamp_tax": stamp,
        "transfer_fee": transfer,
        "total": commission + stamp + transfer,
    }


def limit_pct(board: str, day: date, is_st: bool) -> Decimal:
    """创业板 2020-08-24 起、科创板一直是 20%；主板 10%，ST 5%。"""
    if board == "STAR" or (board == "CHINEXT" and day >= date(2020, 8, 24)):
        return Decimal("0.20")
    return Decimal("0.05") if is_st else Decimal("0.10")


def price_limits(board: str, preclose: Decimal, day: date, is_st: bool) -> tuple[Decimal, Decimal]:
    p = limit_pct(board, day, is_st)
    return cent(preclose * (1 + p)), cent(preclose * (1 - p))
