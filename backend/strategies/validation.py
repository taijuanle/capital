"""保存用户规则前的校验（contracts/strategy-definition.md“校验规则”）。

resolve() 已经检查格式、指标、资金计划和参数范围；这里补上表单能填出来、但跑起来没有意义的值，
并把“只会买不会卖”变成需要确认的提醒。内置策略和模板也必须通过 check_values。
"""

from __future__ import annotations

import copy
import re

from backend.strategies.definition import StrategyDefinition, StrategyError, resolve, warnings

NAME_MAX = 40
_PARAM_NAME = re.compile(r"^\w+$")


class NeedsConfirm(StrategyError):
    def __init__(self, messages: list[str]):
        super().__init__("；".join(messages))
        self.messages = messages


def prepare_user(
    raw: dict, strategy_id: str, version: int, *, confirm_no_exit: bool = False
) -> tuple[dict, StrategyDefinition]:
    """返回要保存的原文和代入默认参数后的定义；id、origin、version 由系统填写。"""
    if not isinstance(raw, dict):
        raise StrategyError("策略定义必须是一个对象")
    out = copy.deepcopy(raw)
    name = str(out.get("name") or "").strip()
    if not name:
        raise StrategyError("请填写规则名称")
    if len(name) > NAME_MAX:
        raise StrategyError(f"规则名称不能超过 {NAME_MAX} 个字")
    out.update(id=strategy_id, name=name, origin="USER", version=version)
    _check_params(out.get("params") or {})
    d = resolve(out)
    check_values(d)
    if not d.sells and not confirm_no_exit:
        raise NeedsConfirm(warnings(d))
    return out, d


def _check_params(params: dict) -> None:
    if not isinstance(params, dict):
        raise StrategyError("params 必须是一个对象")
    for key, p in params.items():
        if not _PARAM_NAME.match(key):
            raise StrategyError(f"参数名“{key}”只能用字母、数字和下划线")
        if not isinstance(p, dict):
            raise StrategyError(f"参数“{key}”格式有误")
        label = p.get("label") or key
        lo, hi = p.get("min"), p.get("max")
        if lo is not None and hi is not None and lo > hi:
            raise StrategyError(f"参数“{label}”的最小值大于最大值")
        default = p.get("default")
        if p.get("type") == "choice":
            if default not in (p.get("choices") or []):
                raise StrategyError(f"参数“{label}”的默认值不在可选项里")
        elif isinstance(default, bool) or not isinstance(default, int | float):
            raise StrategyError(f"参数“{label}”的默认值必须是数字")
        elif p.get("type") == "int" and default != int(default):
            raise StrategyError(f"参数“{label}”必须是整数")


def check_values(d: StrategyDefinition) -> None:
    for i, step in enumerate(d.exit, 1):
        if not step.when.conditions():
            raise StrategyError(f"第 {i} 批卖出没有条件，会在买入后立刻卖出")
        v = step.sell.value
        if step.sell.kind == "POSITION_PERCENT" and not 0 < v <= 1:
            raise StrategyError(f"第 {i} 批卖出的比例要在 0 到 100% 之间")
        if step.sell.kind == "SHARES" and (v <= 0 or v != int(v)):
            raise StrategyError(f"第 {i} 批卖出的股数要是正整数")
    t = d.trailing_take_profit
    if t is not None and (t.activate_profit < 0 or t.drawdown_from_peak <= 0):
        raise StrategyError("回落止盈的启动盈利不能为负，回落幅度要大于 0")
    if d.stop_loss is not None and not 0 < d.stop_loss.value < 1:
        raise StrategyError("止损比例要在 0 到 100% 之间")
    if d.add is not None and d.add.step is not None and d.add.step <= 0:
        raise StrategyError("加仓间隔要大于 0")
    if d.sizing.value is not None and d.sizing.value <= 0:
        raise StrategyError("每次买入的数量要大于 0")
    if d.sizing.kind in ("TARGET_PERCENT", "INITIAL_PERCENT") and d.sizing.value > 1:
        raise StrategyError("按比例买入时比例不能超过 100%")
    if d.fund_plan is not None and any(w <= 0 for w in d.fund_plan.tier_weights):
        raise StrategyError("资金计划每一档的比例都要大于 0")
    if not 0 <= d.order.limit_offset < 0.5:
        raise StrategyError("限价偏移要在 0 到 50% 之间")
