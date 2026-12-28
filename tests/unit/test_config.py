import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from backend.config import ConfigError, load_config

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


@pytest.fixture
def config_copy(tmp_path: Path) -> Path:
    target = tmp_path / "config"
    shutil.copytree(CONFIG_DIR, target)
    return target


def _edit(path: Path, mutate) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def test_loads_project_config():
    cfg = load_config(CONFIG_DIR)
    assert len(cfg.universe.stocks) == 23
    assert sum(s.market == "CN" for s in cfg.universe.stocks) == 12
    assert {b.symbol for b in cfg.universe.benchmarks} == {"000300.SH", "SPY", "QQQ"}
    assert cfg.defaults.initial_cash["CN"] == Decimal("300000")


def test_stamp_tax_changes_on_2023_08_28():
    cfg = load_config(CONFIG_DIR)
    assert cfg.fees.cn_on(date(2023, 8, 25)).stamp_tax_sell == Decimal("0.001")
    assert cfg.fees.cn_on(date(2023, 8, 28)).stamp_tax_sell == Decimal("0.0005")
    assert cfg.fees.cn_on(date(2023, 8, 28)).commission_min == Decimal("5")


def test_chinext_limit_changes_on_2020_08_24():
    cn = load_config(CONFIG_DIR).markets["CN"]
    assert cn.limit_pct_for("CHINEXT", False, date(2020, 8, 21)) == Decimal("0.10")
    assert cn.limit_pct_for("CHINEXT", False, date(2020, 8, 24)) == Decimal("0.20")
    assert cn.limit_pct_for("MAIN", True, date(2021, 1, 4)) == Decimal("0.05")
    us = load_config(CONFIG_DIR).markets["US"]
    assert us.limit_pct_for("US", False, date(2021, 1, 4)) is None


def test_missing_field_reports_location(config_copy: Path):
    _edit(config_copy / "markets.yaml", lambda d: d["CN"].pop("lot_size"))
    with pytest.raises(ConfigError) as err:
        load_config(config_copy)
    assert "markets.yaml" in str(err.value)
    assert "lot_size" in str(err.value)


def test_unknown_board_reports_location(config_copy: Path):
    _edit(config_copy / "universe.yaml", lambda d: d["stocks"][2].update(board="GEM"))
    with pytest.raises(ConfigError) as err:
        load_config(config_copy)
    assert "universe.yaml" in str(err.value)
    assert "stocks.2.board" in str(err.value)


def test_duplicate_symbol_rejected(config_copy: Path):
    _edit(config_copy / "universe.yaml", lambda d: d["stocks"].append(dict(d["stocks"][0])))
    with pytest.raises(ConfigError, match="600519.SH"):
        load_config(config_copy)


def test_fee_segment_without_base_rejected(config_copy: Path):
    _edit(config_copy / "fees.yaml", lambda d: d["CN"][0].pop("commission_min"))
    with pytest.raises(ConfigError, match="commission_min"):
        load_config(config_copy)


def test_us_valuation_fields():
    u = load_config(CONFIG_DIR).universe
    assert u.get("AAPL").cik == "0000320193"
    assert u.get("TSM").cik is None and "新台币" in u.get("TSM").valuation_note
    assert u.get("BRK-B").valuation_note
    assert sum(s.cik is not None for s in u.stocks) == 9
    assert u.sources["US"].fundamentals == "sec"
    assert u.sec_user_agent


def test_cik_must_be_ten_digits(config_copy: Path):
    def mutate(d):
        next(s for s in d["stocks"] if s["symbol"] == "AAPL")["cik"] = "320193"

    _edit(config_copy / "universe.yaml", mutate)
    with pytest.raises(ConfigError, match="cik"):
        load_config(config_copy)


def test_cik_and_note_are_exclusive(config_copy: Path):
    def mutate(d):
        next(s for s in d["stocks"] if s["symbol"] == "AAPL")["valuation_note"] = "x"

    _edit(config_copy / "universe.yaml", mutate)
    with pytest.raises(ConfigError, match="AAPL"):
        load_config(config_copy)


def test_cik_only_for_us(config_copy: Path):
    _edit(config_copy / "universe.yaml", lambda d: d["stocks"][0].update(cik="0000320193"))
    with pytest.raises(ConfigError, match="600519.SH"):
        load_config(config_copy)


def test_sec_user_agent_required_when_cik_present(config_copy: Path):
    _edit(config_copy / "universe.yaml", lambda d: d.pop("sec_user_agent"))
    with pytest.raises(ConfigError, match="sec_user_agent"):
        load_config(config_copy)
