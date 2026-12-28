# Contract: 配置文件

配置在启动时读取，并用 pydantic 校验；校验失败时拒绝启动，并说明是哪一行出错。每次运行都把用到的配置写入运行记录的 `config_snapshot`。

第二版在 `universe.yaml` 增加了美股的 `cik`、`valuation_note`、财报来源和 `sec_user_agent`，见 [第二版 config-files.md](../../002-backtest-v2/contracts/config-files.md)。

## `config/universe.yaml`

```yaml
stocks:
  - {symbol: 600519.SH, name: 贵州茅台, market: CN, board: MAIN}
  - {symbol: 300750.SZ, name: 宁德时代, market: CN, board: CHINEXT}
  - {symbol: 688981.SH, name: 中芯国际, market: CN, board: STAR}
  - {symbol: NVDA, name: 英伟达, market: US, board: US}
  # ……共 23 只，见 docs/product-plan.md 第 4 节
benchmarks:
  - {symbol: 000300.SH, name: 沪深300, market: CN, board: INDEX}
  - {symbol: SPY, name: 标普500 ETF, market: US, board: US}
  - {symbol: QQQ, name: 纳斯达克100 ETF, market: US, board: US}
market_benchmark: {CN: 000300.SH, US: SPY}   # 必须在 benchmarks 里，且市场一致
sources:
  CN: {primary: baostock, verify: akshare_sina}
  US: {primary: yfinance, verify: akshare_sina_us}
history_start: 2001-01-01
```

## `config/markets.yaml`

```yaml
CN:
  calendar: XSHG
  currency: CNY
  lot_size: 100
  settlement_days: 1
  price_tick: 0.01
  odd_lot_sell_all_only: true
  limit_pct:                      # 按生效日期分段；取交易日适用的最后一段
    - {board: MAIN,    st: false, from: 1996-12-16, pct: 0.10}
    - {board: MAIN,    st: true,  from: 1998-04-22, pct: 0.05}
    - {board: CHINEXT, st: false, from: 2009-10-30, pct: 0.10}
    - {board: CHINEXT, st: true,  from: 2009-10-30, pct: 0.05}
    - {board: CHINEXT, st: false, from: 2020-08-24, pct: 0.20}
    - {board: CHINEXT, st: true,  from: 2020-08-24, pct: 0.20}
    - {board: STAR,    st: false, from: 2019-07-22, pct: 0.20}
    - {board: STAR,    st: true,  from: 2019-07-22, pct: 0.20}
  first_days_unlimited: 5         # 上市前 5 个交易日不做限制；回测中这几天禁止交易
US:
  calendar: XNYS
  currency: USD
  lot_size: 1
  settlement_days: 0
  price_tick: 0.01
```

## `config/fees.yaml`

```yaml
CN:
  - from: 1900-01-01
    commission_rate: 0.00025
    commission_min: 5
    stamp_tax_sell: 0.001
    transfer_fee_rate: 0.00001
    slippage: 0.0005
  - from: 2023-08-28
    stamp_tax_sell: 0.0005        # 未写的字段沿用上一段
US:                               # 富途固定式，2026-12-27 查询
  - from: 1900-01-01
    commission_per_share: 0.0049
    commission_min: 0.99
    platform_per_share: 0.005
    platform_min: 1.0
    commission_platform_cap_rate: 0.005
    settlement_per_share: 0.003
    sec_fee_enabled: false
    slippage: 0.0005
```

说明：

- 过户费 0.001% 是 2022-04-29 起的现行标准。更早的历史费率第一版统一按现行标准计算，并在结果页说明；以后需要时再按日期分段。
- 佣金在买入和卖出时都收；印花税只在卖出时收。

## `config/defaults.yaml`

```yaml
initial_cash: {CN: 300000, US: 30000}
default_range: {start: 2020-08-01, end: latest}
risk_free_rate: 0.0
compare_tier_options: [1, 3, 5]
diagnostic_windows: [60, 120, 250]
```
