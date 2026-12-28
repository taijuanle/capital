# REST API 第二版新增与改动

沿用 [第一版 rest-api.md](../../001-backtest-v1/contracts/rest-api.md) 的约定：前缀 `/api`，错误返回 `{error: {code, message, ...}}`，金额为字符串，比例为小数。

## 交易费用

| 方法与路径 | 说明 |
|---|---|
| `GET /api/fees` | 各市场当前生效的默认费率和可改字段：`{CN: {rates, editable, limits, fixed, labels, segments}, US: {...}}`；`fixed` 为只显示的监管类费用，`limits` 为可改字段的上限（`null` 表示只要求不小于 0），`segments` 为按生效日期分段的完整费率（印花税 2023-08-28 起减半） |

`POST /api/backtests` 的 body 增加可选 `fees: {字段: 数值字符串}`。不允许的字段、负数、超出上限返回 400 `BAD_FEES`，`message` 写明哪个字段为什么不行。`POST /api/compare/exits`、`/api/compare/tiers`、`/api/robustness` 同样接受 `fees`。

结果的 `summary.notes` 在使用了自定义费用时包含一条“本次使用了自定义费用：佣金率 0.01%（默认 0.025%）、最低佣金 0 元（默认 5 元）”。运行记录的 `request.fees` 存整理后的覆盖值（`"0.0010"` 存为 `"0.001"`），重算沿用；回测页的“卖出规则对比”“资金分档对比”“参数稳健性”都带上同一组 `fees`。

## 参数稳健性

| 方法与路径 | 说明 |
|---|---|
| `POST /api/robustness` | body：`{symbol, strategy_id, start?, end?, params?, initial_cash?, fees?, axes: [{param, from, to, step}]}`，1–2 个轴。返回 202 `{job_id, total}`。组合数超过 200 返回 400 `TOO_MANY_COMBINATIONS`（带 `count`、`limit`）；参数不是数值或不属于该策略返回 400 `BAD_AXIS` |
| `GET /api/robustness/jobs/{job_id}` | `{status: RUNNING \| DONE \| FAILED, done, total, run_id?, message?}`；DONE 时 `run_id` 指向 ROBUSTNESS 运行记录 |

`GET /api/runs/{run_id}` 对 ROBUSTNESS 记录返回 data-model.md“参数网格运行”的结构，另有 `notes`（与单次回测的结果说明相同，例如自定义费用）。不合法的组合（例如短均线不小于长均线）列在 `skipped: [{params, reason}]`，`summary.count` 只数算出了“比买入持有”的组合。同一时间只允许一个网格任务，已有任务在跑时返回 409 `BUSY`。整数参数的步长不足 1 时按 1 算，组合数按取整去重后的取值计。

## 报告与表格导出

| 方法与路径 | 说明 |
|---|---|
| `GET /api/runs/{run_id}/report` | 返回 `text/html; charset=utf-8`，`Content-Disposition: attachment`，文件名见 data-model.md。不支持的记录类型返回 400 `NOT_EXPORTABLE` |
| `GET /api/runs/{run_id}/export?table=fills\|equity\|rows` | 返回带 BOM 的 UTF-8 CSV；记录里没有这张表时返回 400 `NOT_EXPORTABLE` |

## 数据

`GET /api/stocks` 的每行增加：

| 字段 | 说明 |
|---|---|
| has_valuation | 有没有估值数据（A 股来自 BaoStock，美股来自 SEC 财报） |
| valuation_from | 第一个有市盈率（大于 0）的交易日 |
| valuation_latest_filed | 美股：估值用到的最近一份财报的公告日；A 股为空 |
| valuation_note | 没有估值数据的原因（台积电、伯克希尔 B） |

`GET /api/stocks/{symbol}/valuation?date=YYYY-MM-DD`：这一天（不是交易日时取之前最近的交易日）的估值，返回 `{date, pe_ttm, pb_mrq, eps_ttm, eps_period_end, eps_filed, method, note}`。美股的 `eps_period_end` 是四个季度里最后一季的期末日，`eps_filed` 是所用财报中最晚的公告日（必定早于 `date`）；A 股这两项为空。没有估值数据返回 404 `NO_VALUATION`，`message` 包含原因。

数据检查新增 `VALUATION_DIFF`（WARN）：最新交易日本地市盈率与核对源相差超过 10%，或一方没有值；`detail` 含 `pe`、`pe_verify`、`eps`、`eps_verify`、`eps_filed`、`diff`、`source`、`note`。

`POST /api/data/update` 对有 `cik` 的美股在行情之后下载财报并重算估值；任务消息里写明“财报：最新公告 2026-11-03”或失败原因。

## 策略

`GET /api/strategies` 的每项增加 `needs_valuation: ["pe" | "pb"]`，回测页据此在所选股票没有估值数据时提前写明原因。

`GET /api/indicators` 的每项把 `markets` 换成 `needs_valuation`：`"pe"`、`"pb"` 或 `null`。`pb` 只有 A 股有，美股的规则里选不到。

`GET /api/compare/exit-variants` 的每项把 `markets` 换成 `needs_valuation: bool`；前端按所选股票的 `has_valuation` 决定是否显示。

策略的市场适用范围检查改为：用到估值类条件的策略，所选股票没有估值数据时返回 400 `NO_VALUATION`，`message` 包含 `valuation_note`。
