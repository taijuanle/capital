"""说明页（FR-028）：每个内置策略和模板都有规则、适用行情、参数、来源四部分。"""

import re

import pytest

from backend.strategies.catalog import builtin_raw, load


@pytest.mark.parametrize("sid", sorted(builtin_raw()))
def test_guide_has_four_parts(sid):
    g = load(sid).guide
    for part in ("rule", "market_fit", "params_text", "source"):
        assert getattr(g, part).strip(), f"{sid} 的说明缺少 {part}"


@pytest.mark.parametrize("sid", sorted(builtin_raw()))
def test_guide_mentions_no_internal_names(sid):
    """说明写给使用者看，不出现参数名、指标名这类代码里的名字。"""
    g = load(sid).guide
    text = " ".join((g.rule, g.market_fit, g.params_text))
    names = set(load(sid).params) | {"drawdown_from_high", "profit_pct", "pe_percentile"}
    leaked = [n for n in names if re.search(rf"\b{re.escape(n)}\b", text)]
    assert not leaked, f"{sid} 的说明里出现了 {leaked}"
