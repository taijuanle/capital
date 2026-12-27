# Data Model: 股票回测模拟器第一版

**Date**: 2026-12-27 | **Spec**: [spec.md](./spec.md) | **Research**: [research.md](./research.md)

金额统一用 Python `Decimal` 计算，存储时保留到 0.0001；价格保留到交易所的最小价位（A 股 0.01 元，美股 0.01 美元，显示时可多保留几位）。日期一律为交易所当地日期，不带时区。

## 1. 数据层

### Stock 股票

| 字段 | 类型 | 说明 |
|---|---|---|
| symbol | str | 统一代码，A 股 `600519.SH`、`300750.SZ`，美股 `AAPL`、`BRK-B` |
| name | str | 中文名或通用名 |
| market | enum | `CN`、`US` |
| board | enum | A 股：`MAIN`、`STAR`、`CHINEXT`；美股：`US` |
| list_date | date | 上市日期，来自数据源 |
| role | enum | `UNIVERSE`（股票池）或 `BENCHMARK`（基准） |

来源：`config/universe.yaml`。`board` 决定涨跌幅分档。

### DailyBar 日线（`data/clean/bars/{market}/{symbol}.parquet`）

| 字段 | 类型 | 说明 |
|---|---|---|
| date | date | 交易日 |
| open, high, low, close | decimal | 当天真实成交价（不复权） |
| preclose | decimal | 前收盘价；A 股取 BaoStock 的除权后前收；美股取前一日收盘，除权日按除权调整 |
| volume | int | 成交量（股），美股按真实股数还原 |
| amount | decimal? | 成交额，A 股有 |
| trade_status | enum | `TRADING`、`SUSPENDED` |
| is_st | bool | A 股 ST 标记；美股恒为 false |
| adj_factor_back | decimal | 后复权因子；后复权价 = 真实价 × 因子 |
| adj_factor_fwd | decimal | 前复权因子，仅用于图表显示 |
| source | str | 例如 `baostock`、`yfinance+split_restore` |
| downloaded_at | date | 下载日期 |

校验规则：

- low ≤ min(open, close) ≤ max(open, close) ≤ high。
- 停牌日 volume = 0。
- 日期必须是交易日历中的交易日。
- 不允许出现重复日期。

### CorporateAction 除权除息（`data/clean/actions/{market}/{symbol}.parquet`）

| 字段 | 类型 | 说明 |
|---|---|---|
| ex_date | date | 除权除息日 |
| cash_dividend_per_share | decimal | 每股现金分红（税前，按当时真实股数） |
| share_ratio | decimal | 每 1 股变为多少股：送转 10 送 5 为 1.5，美股 10 拆 1 为 10 |
| source, downloaded_at | | 同上 |

第一版不扣分红税，并在结果页说明。

### ValuationRecord 估值（`data/clean/valuation/CN/{symbol}.parquet`）

| 字段 | 类型 | 说明 |
|---|---|---|
| date | date | 交易日 |
| pe_ttm | decimal? | 滚动市盈率；亏损期为负或为空 |
| pb_mrq | decimal? | 市净率 |
| source, downloaded_at | | |

### RawFile 原始文件（`data/raw/{source}/{downloaded_at}/{symbol}_{kind}.csv`）

- 原样保存，只增不改。
- 清洗记录通过 `source` 和 `downloaded_at` 追溯到原始文件。

### DataCheckResult 数据检查结果（DuckDB 表 `data_checks`）

| 字段 | 类型 | 说明 |
|---|---|---|
| symbol | str | |
| checked_at | timestamp | |
| check | enum | `MISSING_DAY`、`OHLC_ORDER`、`ABNORMAL_JUMP`、`SOURCE_DIFF`、`DUPLICATE` |
| date | date | 出问题的日期 |
| detail | json | 例如两个来源的价格 |
| severity | enum | `INFO`、`WARN`、`ERROR` |
| explanation | str? | 人工解释，例如“当天除权” |

股票状态由检查结果汇总：有 ERROR 为“不可用”，有未解释的 WARN 为“需核对”，否则为“正常”。

### DataVersion 数据版本

运行时由 `repository` 计算：`{symbol: sha256(parquet 文件内容)}`，写入运行记录。

## 2. 市场规则层

### MarketRules 市场规则（来自 `config/markets.yaml`）

| 字段 | 说明 |
|---|---|
| market | `CN`、`US` |
| calendar | `XSHG`、`XNYS` |
| lot_size | CN 100，US 1 |
| settlement_days | CN 1（T+1），US 0 |
| price_tick | 0.01 |
| limit_pct | 按板块、是否 ST、生效日期分段的列表 |

### FeeSchedule 费用（来自 `config/fees.yaml`）

- 按生效日期分段，每段包含佣金、最低佣金、印花税（只在卖出收取）、过户费、平台费、交收费和滑点。
- 计算时取交易日适用的那一段。

## 3. 引擎层

### Order 订单

| 字段 | 类型 | 说明 |
|---|---|---|
| order_id | str | 一次运行内按顺序编号，例如 `O0001` |
| symbol | str | |
| side | enum | `BUY`、`SELL` |
| order_type | enum | `MARKET_OPEN`、`LIMIT`、`STOP`、`TAKE_PROFIT` |
| quantity_spec | QuantitySpec | 见下 |
| limit_price | decimal? | 限价单、止盈单 |
| stop_price | decimal? | 止损单 |
| valid_days | int | 有效交易日数，默认 1 |
| created_on | date | 产生信号的日期 |
| active_from | date | 最早可成交日 = created_on 的下一个交易日 |
| expires_on | date | |
| status | enum | 见状态流转 |
| reason | str | 决策来源给出的理由，例如“回撤 30% 第 1 档” |
| tier | int? | 资金计划档位 |

**QuantitySpec 数量写法**：

- `{kind: SHARES, value}`：按股数。
- `{kind: AMOUNT, value}`：按金额，只能用于买入。
- `{kind: TARGET_PERCENT, value}`：按目标仓位，只能用于买入。
- `{kind: POSITION_PERCENT, value}`：按持仓比例，只能用于卖出。

在成交当天按开盘时的账户状态换算成股数，并向下取整到一手。

**状态流转**：

```text
SUBMITTED ──(进入 active_from)──▶ ACTIVE
ACTIVE ──成交──▶ FILLED
ACTIVE ──部分成交（只在资金或可卖不足时缩减）──▶ FILLED（数量减少，记阻挡）
ACTIVE ──当天不满足，仍在有效期──▶ ACTIVE
ACTIVE ──到期──▶ EXPIRED（记阻挡）
SUBMITTED/ACTIVE ──检查不通过（不够一手、资金计划已满等）──▶ REJECTED（记阻挡）
SUBMITTED/ACTIVE ──手动撤单──▶ CANCELLED
```

### Fill 成交

| 字段 | 类型 | 说明 |
|---|---|---|
| fill_id | str | |
| order_id | str | |
| date | date | |
| side | enum | |
| price | decimal | 含滑点的成交价 |
| quantity | int | |
| commission, stamp_tax, transfer_fee, platform_fee, settlement_fee | decimal | 各项费用 |
| slippage_cost | decimal | 滑点造成的金额差 |
| cash_after | decimal | 成交后现金 |

### Lot 持仓批次

| 字段 | 类型 | 说明 |
|---|---|---|
| lot_id | str | |
| symbol | str | |
| buy_date | date | |
| quantity | int | 剩余数量 |
| cost_price | decimal | 含费用的每股成本 |
| sellable_from | date | CN 为 buy_date 的下一个交易日，US 为 buy_date |

- 卖出按先进先出扣减批次。
- 可卖数量 = 所有 `sellable_from ≤ 今天` 的批次数量之和。
- 除权时按比例调整数量和成本价。
- 零股规则：卖出数量必须是 100 的整数倍；只有一次卖完全部持仓时，才允许不是 100 的整数倍。

### Account 账户

| 字段 | 说明 |
|---|---|
| currency | `CNY`、`USD` |
| initial_cash | |
| cash | |
| lots | 持仓批次列表 |
| fund_plan_state | 资金计划状态 |

派生值：持仓数量、平均成本、市值、总资产、仓位比例。决策来源只能拿到只读快照 `AccountSnapshot`。

### FundPlan 资金计划

| 字段 | 说明 |
|---|---|
| tiers | 档数 |
| tier_weights | 每档占计划资金的比例，长度 = tiers；之和 ≤ 1 − reserve_cash_pct |
| reserve_cash_pct | 始终保留的现金比例 |
| base_on | `INITIAL`（按初始资金）或 `EQUITY_AT_ROUND_START`（按本轮开始时的总资产），默认后者 |

FundPlanState 记录：本轮已用档数、每档实际投入金额。一轮清仓后重置。

检查规则（撮合买单时执行）：

- 该买单对应的档位已用完：拒绝，原因为 `FUND_PLAN_EXHAUSTED`。
- 买入后现金低于总资产 × reserve_cash_pct：缩减到不突破为止，不够一手则拒绝，原因为 `RESERVE_CASH`。

### BlockedEvent 阻挡记录

| 字段 | 说明 |
|---|---|
| date | |
| order_id | |
| reason | `LIMIT_UP`、`LIMIT_DOWN`、`SUSPENDED`、`LESS_THAN_LOT`、`T_PLUS_1`、`INSUFFICIENT_CASH`、`FUND_PLAN_EXHAUSTED`、`RESERVE_CASH`、`LIMIT_NOT_REACHED`、`EXPIRED`、`NOT_LISTED`、`ODD_LOT` |
| detail | 白话说明，例如“2021-02-18 开盘涨停，开盘价单无法买入” |
| reduced_quantity | 被缩减时，原数量和实际数量 |

### DailySnapshot 每日记录

date、close、cash、quantity、market_value、equity、position_pct、buy_hold_equity（同区间买入持有：首日开盘全仓买入，同样的撮合、费用和除权规则）。

## 4. 决策来源层

### StrategyDefinition 策略定义

格式见 [contracts/strategy-definition.md](./contracts/strategy-definition.md)。

| 字段 | 说明 |
|---|---|
| strategy_id | 内置用固定 ID，例如 `tpl.my_method`；用户规则用 `user.{uuid}` |
| name, origin | origin 为 `BUILTIN`、`TEMPLATE`、`USER` |
| market_scope | `CN`、`US`、`ALL`；估值模板为 `CN` |
| components | 环境、建仓、加仓、卖出、止损、止盈、仓位、资金计划 |
| params | 可调参数及默认值 |
| guide | 说明页内容：规则、适用行情、参数含义、来源 |
| version | 每次保存加 1 |

用户规则保存在 DuckDB 表 `user_strategies` 中，内置策略和模板存在 `backend/strategies/templates/*.yaml`。

## 5. 结果分析层

### RoundTrip 交易轮次

一轮从持仓由 0 变为正数开始，到再次归 0 结束。

| 字段 | 说明 |
|---|---|
| round_id | |
| start_date, end_date | 区间结束时未清仓的，end_date 为空，按最后一天收盘价估值 |
| fills | 本轮的成交 ID |
| avg_cost | 加权平均成本 |
| pnl, pnl_pct | 含全部费用 |
| max_floating_loss_pct | 本轮最大浮亏 |
| longest_underwater_days | 本轮最长连续浮亏天数 |

### SellDiagnostic 每笔卖出的诊断

| 字段 | 说明 |
|---|---|
| fill_id | |
| sell_price | |
| is_loss | 卖出价低于当时平均成本 |
| max_rise_60 / 120 / 250 | 卖出后 N 个交易日内最高收盘价相对卖出价的涨幅；剩余天数不足 N 时按实际天数计算，并标注 |
| hold_to_end_diff | 卖出的股数如果拿到区间结束，金额多或少多少 |
| max_rebound | 仅亏损卖出：卖出后区间内的最大反弹 |
| days_to_sell_price | 仅亏损卖出：多少个交易日后收盘价回到卖出价；没回到则为空，显示“区间内未回到” |
| days_to_cost | 仅亏损卖出：回到当时平均成本的天数 |

诊断只用于事后分析，可以使用卖出日以后的数据；它不参与任何决策，所以不违反原则 II。

### RunDiagnostics 整次诊断

- 汇总每笔卖出的诊断。
- 最大浮亏、最长浮亏天数。
- 资金不足次数：阻挡原因为 INSUFFICIENT_CASH、FUND_PLAN_EXHAUSTED、RESERVE_CASH 的买单数量。
- 平均持仓成本与区间均价的比较。

### Metrics 指标

产品方案第 9 节的全部指标。每个指标是 `{key, label, value, unit, explanation}`，explanation 是白话解释。

## 6. 存储（DuckDB `data/capital.duckdb`）

### Run 运行记录（表 `runs`）

| 字段 | 说明 |
|---|---|
| run_id | |
| kind | `BACKTEST`、`REPLAY`、`COMPARE_ITEM` |
| created_at | |
| symbol, start, end | |
| strategy_snapshot | 策略定义全文（JSON） |
| config_snapshot | 市场规则、费用、初始资金（JSON） |
| data_version | 见数据版本 |
| engine_version | 后端版本号 |
| result | 成交、阻挡、每日记录、轮次、指标、诊断（JSON；每日记录较大时存为 Parquet 文件路径） |
| parent_id | 对比任务的总记录 |

### ReplaySession 重放会话（表 `replay_sessions`）

| 字段 | 说明 |
|---|---|
| session_id | |
| symbol, start_date, current_date, end_date | 表中 current_date 列名为 `today_date`（current_date 是 SQL 保留字）；end_date 为数据最后一天，不返回给前端 |
| blind | 是否盲测 |
| compare_strategy_id | 结束后用于对比的策略 |
| initial_cash, seed | 初始资金；随机起点的种子（固定起点时为空） |
| status | `ACTIVE`、`FINISHED` |
| orders | 列名 `events`：用户的每一次下单和撤单及当天日期，按发生顺序保存；服务重启后从起点重新推进并按原顺序重放，得到完全相同的会话 |
| journal | `[{date, text}]` 交易日记 |
| run_id | 结束后生成的运行记录 |

**状态流转**：创建后为 ACTIVE；之后可以多次推进或下单；推进到结束日或用户点结束时变为 FINISHED，并生成运行记录。

## 7. 关系

```text
Stock 1─* DailyBar
Stock 1─* CorporateAction
Stock 1─* ValuationRecord（仅 A 股）
Run *─1 StrategyDefinition（保存快照，不引用）
Run 1─* Order 1─* Fill
Run 1─* BlockedEvent
Run 1─* RoundTrip 1─* Fill
Fill(卖出) 1─1 SellDiagnostic
Account 1─* Lot
ReplaySession 1─0..1 Run
```
