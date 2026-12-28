# 策略定义第二版新增

格式沿用 [第一版 strategy-definition.md](../../001-backtest-v1/contracts/strategy-definition.md)，只新增指标和模板。

## 新增指标

| 名称 | 中文名 | 参数（默认） | 说明 |
|---|---|---|---|
| `macd` | MACD | fast 12、slow 26、signal 9、line `dif` / `dea` / `hist` | 快线 DIF、慢线 DEA、柱 DIF − DEA；用后复权收盘价 |
| `bollinger` | 布林带 | n 20、k 2、band `upper` / `middle` / `lower` | 中轨为 N 日均线，上下轨为中轨 ± K 倍总体标准差 |
| `rsrs` | RSRS 标准分 | n 18、m 600 | 最近 n 天最高价对最低价回归的斜率，在最近 m 天里的标准分；用后复权价 |
| `pb_percentile` | 市净率历史分位 | years 5 | 同 `pe_percentile`，只有 A 股 |

估值类指标（`pe_percentile`、`pb_percentile`）不再按市场限制，改为按“这只股票有没有这项估值数据”限制；`IndicatorSpec` 用 `needs_valuation: pe | pb` 表示。

## 新增模板

| 编号 | 名称 | 买入 | 卖出 |
|---|---|---|---|
| `builtin.rsrs` | RSRS 择时 | `rsrs(n, m)` cross_above `${buy}`（0.7） | `rsrs(n, m)` cross_below `${sell}`（−0.7），全部卖出 |
| `builtin.bollinger` | 布林带均值回归 | `close` < `bollinger(band=lower)` | `close` > `bollinger(band=middle)`，全部卖出 |
| `builtin.macd` | MACD | `macd(line=dif)` cross_above `macd(line=dea)` | `macd(line=dif)` cross_below `macd(line=dea)`，全部卖出 |

三个模板都是全仓买入（`TARGET_PERCENT 1.0`），参数开放：RSRS 的 n、m、buy、sell；布林带的 n、k；MACD 的 fast、slow、signal。

`tpl.valuation_low` 的 `market_scope` 由 `CN` 改为 `ALL`。
