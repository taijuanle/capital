"""条件求值：把策略定义里的条件按当天的历史视图算成真假。同一天内指标结果会缓存。"""

from __future__ import annotations

import math

import numpy as np

from backend.strategies.definition import (
    Condition,
    ConditionGroup,
    IndicatorRef,
    StrategyDefinition,
)
from backend.strategies.indicators import REGISTRY, IndicatorInput, compute


class Evaluator:
    def __init__(self, inp: IndicatorInput):
        self.inp = inp
        self._cache: dict[tuple, np.ndarray] = {}

    def series(self, name: str, params: dict) -> np.ndarray:
        key = (name, tuple(sorted(params.items())))
        if key not in self._cache:
            self._cache[key] = compute(name, self.inp, params)
        return self._cache[key]

    def value(self, name: str, params: dict | None = None) -> float:
        s = self.series(name, params or {})
        return float(s[-1]) if len(s) else math.nan

    def _right(self, c: Condition) -> np.ndarray | float:
        if isinstance(c.value, IndicatorRef):
            return self.series(c.value.indicator, c.value.params)
        return float(c.value)

    def check(self, c: Condition) -> bool:
        left = self.series(c.indicator, c.params)
        right = self._right(c)
        if len(left) == 0:
            return False
        if c.op in ("cross_above", "cross_below"):
            if len(left) < 2:
                return False
            r = right if isinstance(right, np.ndarray) else np.array([right, right])
            if len(r) < 2:
                return False
            a0, a1, b0, b1 = left[-2], left[-1], r[-2], r[-1]
            if any(math.isnan(x) for x in (a0, a1, b0, b1)):
                return False
            if c.op == "cross_above":
                return bool(a0 <= b0 and a1 > b1)
            return bool(a0 >= b0 and a1 < b1)
        a = left[-1]
        b = right[-1] if isinstance(right, np.ndarray) else right
        if math.isnan(a) or math.isnan(b):
            return False
        return bool(
            {
                ">": a > b,
                ">=": a >= b,
                "<": a < b,
                "<=": a <= b,
            }[c.op]
        )

    def check_all(self, conds: list[Condition]) -> bool:
        return all(self.check(c) for c in conds)

    def check_group(self, g: ConditionGroup) -> bool:
        if not self.check_all(g.all):
            return False
        return not g.any or any(self.check(c) for c in g.any)

    # ---- 买入条件最早哪天能判断 ----

    def _ready(self, c: Condition) -> tuple[int | None, str]:
        """条件里的指标都有值的第一天（下标）；None 表示一直没有值。估值和持仓类不算。"""
        refs = [(c.indicator, c.params)]
        if isinstance(c.value, IndicatorRef):
            refs.append((c.value.indicator, c.value.params))
        first, label = 0, ""
        for name, params in refs:
            spec = REGISTRY[name]
            if spec.kind == "state" or spec.needs_valuation:
                continue
            valid = np.flatnonzero(~np.isnan(self.series(name, params)))
            if not len(valid):
                return None, spec.label
            if valid[0] >= first:
                first, label = int(valid[0]), spec.label
        return first, label

    def entry_ready(self, d: StrategyDefinition) -> tuple[int | None, str]:
        """环境过滤和建仓条件都能判断的第一天（下标）和拖到最晚的指标。"""
        need = [self._ready(c) for c in [*d.environment, *d.entry.all]]
        if d.entry.any:
            ready = [r for r in (self._ready(c) for c in d.entry.any) if r[0] is not None]
            need.append(min(ready) if ready else (None, self._ready(d.entry.any[0])[1]))
        if not need:
            return 0, ""
        never = [r for r in need if r[0] is None]
        return never[0] if never else max(need)
