"""读取并校验 config/ 下的四个配置文件（contracts/config-files.md）。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

Market = Literal["CN", "US"]
Board = Literal["MAIN", "CHINEXT", "STAR", "US", "INDEX"]

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"


class ConfigError(Exception):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class StockConfig(_Strict):
    symbol: str
    name: str
    market: Market
    board: Board
    list_date: date | None = None


class SourceConfig(_Strict):
    primary: str
    verify: str | None = None


class UniverseConfig(_Strict):
    stocks: list[StockConfig]
    benchmarks: list[StockConfig]
    # 每个市场回测时对照、大盘过滤用的基准，必须在 benchmarks 里
    market_benchmark: dict[Market, str]
    sources: dict[Market, SourceConfig]
    history_start: date

    @model_validator(mode="after")
    def _unique_symbols(self) -> UniverseConfig:
        seen: set[str] = set()
        for s in [*self.stocks, *self.benchmarks]:
            if s.symbol in seen:
                raise ValueError(f"股票代码重复：{s.symbol}")
            seen.add(s.symbol)
        by_symbol = {b.symbol: b for b in self.benchmarks}
        for market, symbol in self.market_benchmark.items():
            if symbol not in by_symbol or by_symbol[symbol].market != market:
                raise ValueError(
                    f"market_benchmark 的 {market} 基准 {symbol} 不在 {market} 的基准列表里"
                )
        return self

    def all_symbols(self) -> list[StockConfig]:
        return [*self.stocks, *self.benchmarks]

    def get(self, symbol: str) -> StockConfig:
        for s in self.all_symbols():
            if s.symbol == symbol:
                return s
        raise KeyError(symbol)


class LimitRule(_Strict):
    board: Board
    st: bool
    from_: date = Field(alias="from")
    pct: Decimal


class MarketConfig(_Strict):
    calendar: str
    currency: Literal["CNY", "USD"]
    lot_size: int = Field(gt=0)
    settlement_days: int = Field(ge=0)
    price_tick: Decimal
    odd_lot_sell_all_only: bool
    first_days_unlimited: int = Field(ge=0)
    limit_pct: list[LimitRule]

    def limit_pct_for(self, board: str, is_st: bool, day: date) -> Decimal | None:
        """交易日 day 适用的涨跌幅；没有涨跌停的市场返回 None。"""
        hits = [r for r in self.limit_pct if r.board == board and r.st == is_st and r.from_ <= day]
        if not hits:
            return None
        return max(hits, key=lambda r: r.from_).pct


class CNFeeRates(_Strict):
    commission_rate: Decimal
    commission_min: Decimal
    stamp_tax_sell: Decimal
    transfer_fee_rate: Decimal
    slippage: Decimal


class USFeeRates(_Strict):
    commission_per_share: Decimal
    commission_min: Decimal
    platform_per_share: Decimal
    platform_min: Decimal
    commission_platform_cap_rate: Decimal
    settlement_per_share: Decimal
    sec_fee_enabled: bool
    slippage: Decimal


class FeeTable:
    """按生效日期分段的费率；后一段未写的字段沿用前一段。"""

    def __init__(self, cn: list[tuple[date, CNFeeRates]], us: list[tuple[date, USFeeRates]]):
        self._cn = cn
        self._us = us

    @staticmethod
    def _pick(segments, day: date):
        chosen = None
        for start, rates in segments:
            if start <= day:
                chosen = rates
        if chosen is None:
            raise ConfigError(f"{day} 没有适用的费率")
        return chosen

    def cn_on(self, day: date) -> CNFeeRates:
        return self._pick(self._cn, day)

    def us_on(self, day: date) -> USFeeRates:
        return self._pick(self._us, day)

    def snapshot(self) -> dict:
        return {
            "CN": [{"from": d.isoformat(), **r.model_dump(mode="json")} for d, r in self._cn],
            "US": [{"from": d.isoformat(), **r.model_dump(mode="json")} for d, r in self._us],
        }


class DefaultsConfig(_Strict):
    initial_cash: dict[Market, Decimal]
    default_range: dict[str, str | date]
    risk_free_rate: Decimal
    compare_tier_options: list[int]
    diagnostic_windows: list[int]


class AppConfig(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True)

    universe: UniverseConfig
    markets: dict[Market, MarketConfig]
    fees: FeeTable
    defaults: DefaultsConfig

    def snapshot(self) -> dict:
        return {
            "markets": {
                k: v.model_dump(mode="json", by_alias=True) for k, v in self.markets.items()
            },
            "fees": self.fees.snapshot(),
            "defaults": self.defaults.model_dump(mode="json"),
        }


def _read_yaml(path: Path) -> object:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise ConfigError(f"缺少配置文件 {path.name}") from e
    except yaml.YAMLError as e:
        raise ConfigError(f"{path.name} 格式错误：{e}") from e


def _validate(model, data, filename: str):
    try:
        return model.model_validate(data)
    except ValidationError as e:
        details = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or '(根)'}: {err['msg']}" for err in e.errors()
        )
        raise ConfigError(f"{filename} 校验失败：{details}") from e


def _fee_segments(raw: list[dict], model, market: str) -> list[tuple[date, BaseModel]]:
    merged: dict = {}
    out = []
    for i, seg in enumerate(sorted(raw, key=lambda s: s["from"])):
        seg = dict(seg)
        start = seg.pop("from")
        merged.update(seg)
        out.append((start, _validate(model, dict(merged), f"fees.yaml {market}[{i}]")))
    return out


def load_config(config_dir: Path | str = DEFAULT_CONFIG_DIR) -> AppConfig:
    config_dir = Path(config_dir)
    universe = _validate(UniverseConfig, _read_yaml(config_dir / "universe.yaml"), "universe.yaml")

    raw_markets = _read_yaml(config_dir / "markets.yaml")
    if not isinstance(raw_markets, dict):
        raise ConfigError("markets.yaml 顶层必须是 CN、US 两个市场")
    markets = {
        name: _validate(MarketConfig, body, f"markets.yaml {name}")
        for name, body in raw_markets.items()
    }

    raw_fees = _read_yaml(config_dir / "fees.yaml")
    if not isinstance(raw_fees, dict) or set(raw_fees) != {"CN", "US"}:
        raise ConfigError("fees.yaml 顶层必须是 CN、US 两个市场")
    fees = FeeTable(
        cn=_fee_segments(raw_fees["CN"], CNFeeRates, "CN"),
        us=_fee_segments(raw_fees["US"], USFeeRates, "US"),
    )

    defaults = _validate(DefaultsConfig, _read_yaml(config_dir / "defaults.yaml"), "defaults.yaml")
    return AppConfig(universe=universe, markets=markets, fees=fees, defaults=defaults)


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    return load_config(DEFAULT_CONFIG_DIR)
