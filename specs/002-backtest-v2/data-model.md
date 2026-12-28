# Data Model: 股票回测模拟器第二版

**Date**: 2026-12-28 | **Plan**: [plan.md](./plan.md)

只列第二版新增或改动的部分；其余沿用 [第一版 data-model.md](../001-backtest-v1/data-model.md)。

## 美股财报（新增）

原始文件：`data/raw/sec/{下载日期}/{代码}_companyfacts.json`，SEC 返回的字节原样保存，只增不改。

清洗后：`data/clean/fundamentals/US/{代码}.parquet`，每行一个申报值：

| 字段 | 说明 |
|---|---|
| period_start | 期间开始日 |
| period_end | 期间结束日 |
| period_kind | `Q`（约 90 天）或 `FY`（约 365 天）；其他长度（如半年、九个月累计）丢弃 |
| eps_diluted | 摊薄每股收益（美元），按申报当时的股本口径 |
| concept | 取自哪一项：`EarningsPerShareDiluted`，没有时为 `EarningsPerShareBasicAndDiluted` |
| filed | 公告日期 |
| form | 报表类型：只保留 10- 开头的（10-Q、10-K、10-K/A 等） |
| accn | SEC 的申报编号，用来追溯原文 |
| source / downloaded_at | `sec`、下载日期 |

## 估值记录（扩展）

`data/clean/valuation/{市场}/{代码}.parquet`。第一版只有 A 股；第二版美股写同一种文件，字段：

| 字段 | A 股 | 美股 |
|---|---|---|
| date | 交易日 | 交易日 |
| pe_ttm | BaoStock `peTTM` | 收盘价 ÷ `eps_ttm`；`eps_ttm` 不大于 0 或无值时为空 |
| pb_mrq | BaoStock `pbMRQ` | 空（research.md R3） |
| eps_ttm | 空 | 当天可用的最近四季摊薄每股收益之和，已按拆股换算到当天口径 |
| eps_period_end | 空 | 四个季度里最后一季的期末日 |
| eps_filed | 空 | 用到的财报中最晚的公告日期（必定早于 date） |
| source / downloaded_at | baostock | sec |

规则（research.md R2、R4）：

- 第 d 天只用 `filed < d` 的申报；同一期间取其中最晚的一版。
- 拆股换算：值 ÷ （公告日之后、d 及以前各次拆股比例之积）。
- 第四季度 = 年报全年 − 同财年前三季（三季都已公告且都在年报期间内时才计算）。
- 最近四季首尾跨度 350–380 天，否则无值。
- 最近一季期末距 d 超过 200 天时无值。

## 股票配置（扩展）

`StockConfig` 新增两个可选字段：

| 字段 | 说明 |
|---|---|
| cik | 美股在 SEC 的公司编号；有它才下载财报 |
| valuation_note | 没有估值数据的原因，显示在数据页和估值类条件旁 |

## 费用设置（新增）

`BacktestRequest.fees`：本次回测覆盖的费率，只能包含本市场允许修改的字段；为空表示全部用默认值。

| 市场 | 可改字段 | 限制 |
|---|---|---|
| CN | commission_rate、commission_min、slippage | 不小于 0；commission_rate ≤ 0.01；slippage ≤ 0.05 |
| US | commission_per_share、commission_min、platform_per_share、platform_min、slippage | 不小于 0；每股费用 ≤ 1 美元；slippage ≤ 0.05 |

覆盖值作用于该市场的全部生效日期分段。运行记录的 `request.fees` 存覆盖值，`config_snapshot.fees` 存实际使用的完整费率表。

## 参数网格运行（新增）

运行记录 `kind = ROBUSTNESS`，一条记录存整个网格。

`request` 在回测请求之外增加：

| 字段 | 说明 |
|---|---|
| axes | `[{param, values: [...]}]`，1–2 个参数，取值已展开、去重、排序 |
| current | 当前参数（网格以它为中心比较），保证出现在取值列表里 |

`result`：

| 字段 | 说明 |
|---|---|
| rows | 每个组合 `{params, total_return, vs_buy_hold, max_drawdown, round_trips, no_money, first_half, second_half}`；`first_half`、`second_half` 各为 `{total_return, vs_buy_hold}` |
| skipped | 不合法的组合和原因 |
| summary | `{count, beat_count, beat_ratio, vs_buy_hold_median, vs_buy_hold_q1, vs_buy_hold_q3, best}` |
| neighbors | 当前参数所在格及其上下左右相邻格的行 |
| halves | `{split_date, first_best: params, first_best_first: {...}, first_best_second: {...}, second_rank, second_count}`；前半段没有任何成交时 `note` 说明 |
| yearly | 当前参数逐年 `[{year, days, strategy_return, buy_hold_return, diff}]`、`beat_years`、`years` |
| bias_warning | “最好的那组是事后挑出来的”提醒文字 |

## 报告（新增，不入库）

由运行记录即时生成的文件，不保存：

- `回测报告_{代码}_{策略名}_{运行编号}.html`：BACKTEST、COMPARE_ITEM、REPLAY、ROBUSTNESS 记录可导出；COMPARE 只导出结果表。
- `{运行编号}_fills.csv`、`{运行编号}_equity.csv`：BACKTEST、REPLAY、COMPARE_ITEM。成交明细只列这只股票所在市场会收的费用（A 股：佣金、印花税、过户费；美股：佣金、平台费、交收费），另有费用合计。
- `{运行编号}_rows.csv`：COMPARE、REPLAY（三方对比）、ROBUSTNESS 的结果表。
