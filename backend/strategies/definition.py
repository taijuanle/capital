"""策略定义（contracts/strategy-definition.md）：读取、代入参数、校验。

原始定义里可以用 "${参数名}" 引用 params；resolve() 代入默认值或用户给的值后再校验。
"""

from __future__ import annotations

import copy
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from backend.strategies.indicators import REGISTRY, IndicatorError, resolve_params


class StrategyError(ValueError):
    pass


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ParamDef(_M):
    label: str
    type: Literal["int", "float", "percent", "choice"]
    default: Any
    min: float | None = None
    max: float | None = None
    choices: list[str] | None = None
    less_than: str | None = None  # 必须小于另一个参数，例如短均线天数小于长均线天数


class IndicatorRef(_M):
    indicator: str
    params: dict[str, Any] = Field(default_factory=dict)


Op = Literal[">", ">=", "<", "<=", "cross_above", "cross_below"]


class Condition(_M):
    indicator: str
    params: dict[str, Any] = Field(default_factory=dict)
    op: Op
    value: float | IndicatorRef


class ConditionGroup(_M):
    """all 全部满足，且 any 为空或满足任一。两者都为空表示无条件。"""

    all: list[Condition] = Field(default_factory=list)
    any: list[Condition] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _single(cls, v):
        if isinstance(v, dict) and "indicator" in v:
            return {"all": [v]}
        if isinstance(v, list):
            return {"all": v}
        return v

    def conditions(self) -> list[Condition]:
        return [*self.all, *self.any]


class AddRule(_M):
    rule: Literal["step", "indicator_step", "conditions", "schedule"]
    # step：比上一档买入价再跌多少；indicator_step：指标比上一档下单时再低多少
    step: float | None = None
    indicator: IndicatorRef | None = None  # indicator_step 看的指标
    conditions: ConditionGroup | None = None
    any_extra: list[Condition] = Field(default_factory=list)
    every: Literal["MONTH", "WEEK"] | None = None  # schedule：每月或每周第一个交易日

    @model_validator(mode="after")
    def _check(self):
        if self.rule in ("step", "indicator_step") and not self.step:
            raise ValueError(f"加仓规则为 {self.rule} 时必须填写 step")
        if self.rule == "indicator_step" and self.indicator is None:
            raise ValueError("加仓规则为 indicator_step 时必须填写 indicator")
        if self.rule == "conditions" and self.conditions is None:
            raise ValueError("加仓规则为 conditions 时必须填写 conditions")
        if self.rule == "schedule" and self.every is None:
            raise ValueError("加仓规则为 schedule 时必须填写 every")
        return self


class SellSpec(_M):
    kind: Literal["POSITION_PERCENT", "SHARES"]
    value: float


class ExitStep(_M):
    when: ConditionGroup
    sell: SellSpec


class TrailingTakeProfit(_M):
    activate_profit: float
    drawdown_from_peak: float


class StopLoss(_M):
    kind: Literal["LOSS_PCT"] = "LOSS_PCT"  # 相对平均持仓成本亏损多少时止损
    value: float


class OrderCfg(_M):
    type: Literal["MARKET_OPEN", "LIMIT"] = "MARKET_OPEN"
    limit_offset: float = 0.0  # 买入限价 = 信号日收盘价 × (1 + 偏移)；卖出 = × (1 − 偏移)
    valid_days: int = Field(1, ge=1)


class Sizing(_M):
    # INITIAL_PERCENT：每次按初始资金的比例买入，定投用
    kind: Literal["FUND_PLAN_TIER", "AMOUNT", "TARGET_PERCENT", "SHARES", "INITIAL_PERCENT"]
    value: float | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.kind != "FUND_PLAN_TIER" and self.value is None:
            raise ValueError(f"仓位写法 {self.kind} 需要填写 value")
        return self


class FundPlanCfg(_M):
    tiers: int = Field(ge=1)
    tier_weights: list[float]
    reserve_cash_pct: float = Field(0.0, ge=0, lt=1)
    base_on: Literal["EQUITY_AT_ROUND_START", "INITIAL_CASH"] = "EQUITY_AT_ROUND_START"


class Guide(_M):
    rule: str = ""
    market_fit: str = ""
    params_text: str = ""
    source: str = ""


class StrategyDefinition(_M):
    id: str
    name: str
    origin: Literal["BUILTIN", "TEMPLATE", "USER"]
    market_scope: Literal["CN", "US", "ALL"] = "ALL"
    version: int = 1
    params: dict[str, ParamDef] = Field(default_factory=dict)
    environment: list[Condition] = Field(default_factory=list)
    entry: ConditionGroup = Field(default_factory=ConditionGroup)
    add: AddRule | None = None
    exit: list[ExitStep] = Field(default_factory=list)
    trailing_take_profit: TrailingTakeProfit | None = None
    stop_loss: StopLoss | None = None
    keep_base_position: float = Field(0.0, ge=0, lt=1)
    reentry: bool = True  # False：第一轮卖到空仓后不再建仓，用于单独看卖出规则
    order: OrderCfg = Field(default_factory=OrderCfg)
    sizing: Sizing
    fund_plan: FundPlanCfg | None = None
    guide: Guide = Field(default_factory=Guide)

    def all_conditions(self) -> list[Condition]:
        out = [*self.environment, *self.entry.conditions()]
        if self.add:
            if self.add.conditions:
                out += self.add.conditions.conditions()
            if self.add.indicator:
                ref = self.add.indicator
                out.append(Condition(indicator=ref.indicator, params=ref.params, op="<=", value=0))
            out += self.add.any_extra
        for s in self.exit:
            out += s.when.conditions()
        return out

    @property
    def sells(self) -> bool:
        return bool(self.exit or self.trailing_take_profit or self.stop_loss)


_REF = re.compile(r"^\$\{(\w+)\}$")


def _param_values(raw: dict, overrides: dict | None) -> dict[str, Any]:
    params = raw.get("params") or {}
    values = {}
    for name, p in params.items():
        v = (overrides or {}).get(name, p.get("default"))
        lo, hi = p.get("min"), p.get("max")
        if lo is not None and v < lo or hi is not None and v > hi:
            raise StrategyError(f"参数“{p.get('label', name)}”超出范围 [{lo}, {hi}]：{v}")
        values[name] = v
    unknown = set(overrides or {}) - set(params)
    if unknown:
        raise StrategyError(f"策略没有参数 {'、'.join(sorted(unknown))}")
    for name, p in params.items():
        other = p.get("less_than")
        if other is None:
            continue
        if other not in params:
            raise StrategyError(f"参数“{p.get('label', name)}”引用了不存在的参数 {other}")
        if values[name] >= values[other]:
            label, other_label = p.get("label", name), params[other].get("label", other)
            raise StrategyError(
                f"{label}要小于{other_label}：现在是 {values[name]} 和 {values[other]}"
            )
    return values


def _substitute(node, values: dict[str, Any]):
    if isinstance(node, str):
        m = _REF.match(node)
        if m:
            if m.group(1) not in values:
                raise StrategyError(f"引用了不存在的参数 {m.group(1)}")
            return values[m.group(1)]
        return node
    if isinstance(node, dict):
        return {k: _substitute(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [_substitute(v, values) for v in node]
    return node


def resolve(raw: dict, overrides: dict | None = None) -> StrategyDefinition:
    """代入参数并校验。overrides 为用户在页面上改过的参数。"""
    values = _param_values(raw, overrides)
    body = {k: v for k, v in raw.items() if k != "params"}
    body = _substitute(copy.deepcopy(body), values)
    body["params"] = raw.get("params") or {}
    try:
        d = StrategyDefinition.model_validate(body)
    except ValidationError as e:
        raise StrategyError(_explain(e)) from e
    _check_semantics(d)
    return d


def _explain(e: ValidationError) -> str:
    lines = []
    for err in e.errors()[:5]:
        loc = ".".join(str(x) for x in err["loc"])
        lines.append(f"{loc}：{err['msg']}")
    return "策略定义有误：" + "；".join(lines)


def _check_semantics(d: StrategyDefinition) -> None:
    for c in d.all_conditions():
        refs = [(c.indicator, c.params)]
        if isinstance(c.value, IndicatorRef):
            refs.append((c.value.indicator, c.value.params))
        for name, params in refs:
            try:
                resolve_params(name, params)
            except IndicatorError as e:
                raise StrategyError(str(e)) from e
            spec = REGISTRY[name]
            if spec.needs_valuation == "pb" and d.market_scope == "US":
                raise StrategyError(f"美股没有市净率数据，不能用“{spec.label}”")
            if c.op.startswith("cross") and spec.kind == "state":
                raise StrategyError(f"指标“{spec.label}”只有当天一个值，不能用上穿、下穿")
    fp = d.fund_plan
    if fp is not None:
        if len(fp.tier_weights) != fp.tiers:
            raise StrategyError("资金计划的档位比例个数必须等于档数")
        if sum(fp.tier_weights) + fp.reserve_cash_pct > 1 + 1e-9:
            raise StrategyError("各档比例之和加保留现金比例不能超过 100%")
    if d.sizing.kind == "FUND_PLAN_TIER" and fp is None:
        raise StrategyError("按资金计划分档买入时必须填写资金计划")


def valuation_needs(d: StrategyDefinition) -> list[str]:
    """策略用到的估值数据：pe 市盈率、pb 市净率。"""
    names = set()
    for c in d.all_conditions():
        names.add(c.indicator)
        if isinstance(c.value, IndicatorRef):
            names.add(c.value.indicator)
    return sorted({REGISTRY[n].needs_valuation for n in names} - {None})


def warnings(d: StrategyDefinition) -> list[str]:
    out = []
    if not d.sells:
        out.append("只会买不会卖：没有设置卖出、回落止盈或止损")
    return out
