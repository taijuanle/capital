"""保存用户规则时的校验：contracts/strategy-definition.md“校验规则”的每一条。"""

import copy

import pytest

from backend.strategies.catalog import builtin_raw, get_raw, load
from backend.strategies.definition import StrategyError
from backend.strategies.validation import NeedsConfirm, check_values, prepare_user


def my_method() -> dict:
    raw = copy.deepcopy(get_raw("tpl.my_method"))
    raw["name"] = "我的方法（改）"
    return raw


def save(raw: dict, **kw):
    return prepare_user(raw, "user.abc", 1, **kw)


def test_copy_of_template_saved_as_user_rule():
    raw = my_method()
    raw["exit"][0]["sell"]["value"] = 0.5
    out, d = save(raw)
    assert (out["id"], out["origin"], out["version"]) == ("user.abc", "USER", 1)
    assert d.exit[0].sell.value == 0.5
    assert raw["origin"] == "TEMPLATE", "传入的原文不应被改动"


def test_builtins_pass_value_checks():
    for sid in builtin_raw():
        check_values(load(sid))


def test_no_exit_needs_confirm():
    raw = my_method() | {"exit": [], "trailing_take_profit": None}
    with pytest.raises(NeedsConfirm) as e:
        save(raw)
    assert e.value.messages == ["只会买不会卖：没有设置卖出、回落止盈或止损"]
    out, _ = save(raw, confirm_no_exit=True)
    assert out["exit"] == []


def test_stop_loss_alone_counts_as_selling():
    raw = my_method() | {"exit": [], "trailing_take_profit": None}
    raw["stop_loss"] = {"kind": "LOSS_PCT", "value": 0.2}
    save(raw)


def test_weights_plus_reserve_over_100_rejected():
    raw = my_method()
    raw["params"]["reserve_cash"]["default"] = 0.2
    with pytest.raises(StrategyError, match="不能超过 100%"):
        save(raw)


def test_tier_count_must_match_weights():
    raw = my_method()
    raw["fund_plan"]["tiers"] = 3
    with pytest.raises(StrategyError, match="个数"):
        save(raw)


def test_valuation_rules_save_for_any_market_except_pb_on_us():
    raw = copy.deepcopy(get_raw("tpl.valuation_low"))
    raw["name"] = "估值"
    raw["market_scope"] = "ALL"
    save(raw, confirm_no_exit=True)
    raw["name"] = "市净率"
    raw["market_scope"] = "US"
    raw["entry"]["all"][0]["indicator"] = "pb_percentile"
    with pytest.raises(StrategyError, match="美股没有市净率"):
        save(raw, confirm_no_exit=True)


def test_param_default_out_of_range_rejected():
    raw = my_method()
    raw["params"]["drawdown_entry"]["default"] = 0.9
    with pytest.raises(StrategyError, match="超出范围"):
        save(raw)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"min": 0.5, "max": 0.1}, "最小值大于最大值"),
        ({"default": "三成"}, "必须是数字"),
        ({"type": "int", "default": 0.3}, "整数"),
        ({"type": "choice", "choices": ["a"], "default": "b"}, "可选项"),
    ],
)
def test_bad_param_definition_rejected(change, message):
    raw = my_method()
    raw["params"]["drawdown_entry"].update(change)
    with pytest.raises(StrategyError, match=message):
        save(raw)


def test_bad_param_name_rejected():
    raw = my_method()
    raw["params"]["回撤"] = raw["params"].pop("drawdown_entry")
    with pytest.raises(StrategyError):
        save(raw)


def test_name_required_and_trimmed():
    with pytest.raises(StrategyError, match="名称"):
        save(my_method() | {"name": "  "})
    out, _ = save(my_method() | {"name": "  新规则 "})
    assert out["name"] == "新规则"
    with pytest.raises(StrategyError, match="40"):
        save(my_method() | {"name": "长" * 41})


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        (("exit", 0, "sell", "value"), 1.5, "0 到 100%"),
        (("exit", 0, "sell", "value"), 0, "0 到 100%"),
        (("exit", 0, "when"), {"all": []}, "没有条件"),
        (("order",), {"type": "LIMIT", "limit_offset": -0.1}, "限价偏移"),
    ],
)
def test_meaningless_values_rejected(path, value, message):
    raw = my_method()
    node = raw
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(StrategyError, match=message):
        save(raw)


def test_stop_loss_range():
    raw = my_method() | {"stop_loss": {"kind": "LOSS_PCT", "value": 1.2}}
    with pytest.raises(StrategyError, match="止损"):
        save(raw)


def test_unknown_field_rejected():
    with pytest.raises(StrategyError):
        save(my_method() | {"colour": "red"})
