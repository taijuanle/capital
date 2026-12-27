# Contract: 接口（REST JSON）

- 服务只监听 `127.0.0.1`，前缀为 `/api`，返回 JSON，日期格式为 `YYYY-MM-DD`。
- 金额和价格以字符串形式返回，避免浮点误差；前端显示时再格式化。
- FastAPI 自动生成的 `/docs` 与本文件保持一致，契约测试在 `tests/contract/`。

错误格式：`{"error": {"code": "NOT_LISTED", "message": "该股票 2020-08-01 尚未上市"}}`，HTTP 状态码为 400、404 或 409。

## 数据

| 方法与路径 | 说明 | 返回 |
|---|---|---|
| `GET /api/stocks` | 股票池和基准 | `[{symbol, name, market, board, role, first_date, last_date, updated_at, status, source, checked_at, verify_source, verify_note, issues}]`，status 取 `OK`、`CHECK`、`UNAVAILABLE`：没有数据或有 ERROR 为 `UNAVAILABLE`，有未解释的 WARN 为 `CHECK`；`issues` 是未解释的 WARN 和 ERROR 条数；`verify_note` 是校验源下载失败的原因 |
| `GET /api/stocks/{symbol}/bars?start&end&after&limit&adjust=none\|fwd` | 日线，图表用。`after` 只返回该日之后的日线，配合 `limit` 取前几根，用于逐日推进；不带 `after` 时 `limit` 取最后几根。重放和逐日推进只用 `adjust=none`，前复权价会随之后的分红送股变化，会泄露未来信息 | `[{date, open, high, low, close, volume, trade_status}]` |
| `GET /api/stocks/{symbol}/checks` | 数据检查结果 | `[{date, check, severity, detail, explanation}]` |
| `POST /api/data/update` | 增量更新，body 为 `{symbols?: []}`，不传表示全部。逐只下载主数据源、下载校验源、检查。同一时间只允许一个任务，已有任务时返回 409 `UPDATE_RUNNING` | `{job_id}` |
| `GET /api/data/update/{job_id}` | 更新进度，status 取 `RUNNING`、`DONE`。进度只在内存里，服务重启后返回 404 | `{job_id, status, done, total, messages: []}` |

## 策略

| 方法与路径 | 说明 |
|---|---|
| `GET /api/strategies` | 全部策略：内置、模板、用户 `[{id, name, origin, market_scope, params}]` |
| `GET /api/strategies/{id}` | 策略定义全文，含 guide |
| `POST /api/strategies` | 保存用户规则，返回 201 和策略摘要；body 为策略定义，id、origin、version 由后端填写（id 为 `user.` 开头）。校验失败返回 400 `INVALID_STRATEGY`；“只会买不会卖”时返回 409 `NO_EXIT`（带 `warnings`），前端确认后带查询参数 `confirm_no_exit=true` 再次提交 |
| `PUT /api/strategies/{id}` | 修改用户规则，版本号加 1；校验和确认流程同 POST |
| `DELETE /api/strategies/{id}` | 删除用户规则，返回 204；已有的运行记录保存了规则快照，不受影响。内置策略和模板修改或删除时返回 403 `READ_ONLY` |
| `GET /api/indicators` | 指标库：`[{name, label, params, markets, explanation}]` |

## 回测

`POST /api/backtests`

```json
{
  "symbol": "600519.SH",
  "start": "2020-08-01",
  "end": "2026-12-25",
  "strategy_id": "tpl.my_method",
  "params": {"drawdown_entry": 0.3},
  "initial_cash": "300000",
  "fee_overrides": null
}
```

返回运行记录 `{run_id, kind, created_at, symbol, strategy_id, strategy_name, request, data_version, engine_version, result}`；`GET /api/runs/{run_id}` 返回同样的结构。result 包含：

| 字段 | 内容 |
|---|---|
| `summary` | `{start_effective, end, notes: []}`；notes 例如“起始日早于首个有数据的交易日，已从 2022-01-05 开始”、“没有触发任何交易”、“只会买不会卖” |
| `metrics` | `{strategy: [...], buy_hold: [...]}`，每项 `{key, label, value, unit, explanation}`；`unit` 为 `%` 时 value 是小数 |
| `equity` | `[{date, equity, buy_hold_equity, position_pct, cash, quantity, close, avg_cost}]` |
| `fills` | `[{fill_id, order_id, date, side, price, quantity, amount, fees: {...}, slippage_cost, cash_after, reason, tier}]` |
| `blocked` | `[{date, order_id, reason, reason_text, detail, requested_quantity, actual_quantity}]` |
| `orders` | 全部订单及最终状态 |
| `round_trips` | 见 data-model |
| `diagnostics` | `{sells: [...], summary: {...}}` |
| `fund_plan` | 策略没有资金计划时为 null；否则 `{tiers, tier_weights, reserve_cash_pct, base_on, rounds: [[{tier, date, amount}]], blocked: {FUND_PLAN_EXHAUSTED, RESERVE_CASH}}`，rounds 为各轮每档实际投入（成交额 + 费用） |
| `markers` | 图表上的买卖标记 |

其他回测接口：

| 方法与路径 | 说明 |
|---|---|
| `GET /api/runs?kind&symbol&limit` | 运行记录列表，新的在前：`[{run_id, kind, created_at, symbol, start, end, strategy_id, strategy_name, total_return, vs_buy_hold, max_drawdown}]`；回测页的“最近回测”用 `kind=BACKTEST` |
| `GET /api/runs/{run_id}` | 读取保存的结果，与首次返回的内容完全相同 |
| `POST /api/runs/{run_id}/rerun` | 按原输入重算；返回新结果，附 `data_changed: bool` |

## 对比

| 方法与路径 | body | 说明 |
|---|---|---|
| `POST /api/compare/strategies` | `{symbol, start, end, initial_cash?, strategy_ids: []}`，1–10 个 | 一只股票对多个策略；市场不适用的策略跳过 |
| `POST /api/compare/stocks` | `{symbols: [] \| "ALL_CN" \| "ALL_US", start, end, strategy_id, params?}` | 一个策略对多只股票；每只用本市场默认本金 |
| `GET /api/compare/exit-variants` | — | 可选的卖出规则 `[{id, label, markets}]`，`markets` 为 `CN` 的只有 A 股能用 |
| `POST /api/compare/exits` | `{symbol, start, end, base_strategy_id, exit_variants: [...]}` | 买入规则固定，换卖出规则；`exit_variants` 不给时跑全部 |
| `POST /api/compare/tiers` | `{symbol, start, end, base_strategy_id, tiers: [1,3,5]}` | 资金分档对比 |

都返回 `{parent_run_id, rows: [{run_id, label, metrics, vs_buy_hold, notes}], bias_warning, skipped: []}`，其中 `bias_warning` 固定返回“事后挑选龙头”的提醒文字，`skipped` 是没能跑的项和原因。多策略对比的行另带 `strategy_id`；多股票对比的行另带 `symbol, market, start_effective, late_start`，`late_start` 为 true 表示这只股票的数据晚于所选开始日。多股票对比的父记录 `symbol` 为空。

## 历史重放

| 方法与路径 | 说明 |
|---|---|
| `GET /api/replays` | 最近的重放会话；盲测且未结束的不返回股票和日期 |
| `POST /api/replays` | `{symbol?, start?, random: bool, blind: bool, compare_strategy_id, initial_cash, seed?}`；random 为 true 时，以固定种子（返回给前端并保存）抽取起点，起点前后至少各留 250 个交易日；random 且不给 symbol 时连股票一起抽。compare_strategy_id 默认“我的方法（组合）” |
| `GET /api/replays/{id}` | 当前状态：today、截至 today 的日线、账户、挂单、成交、日记。账户里的 `max_buy_quantity` 是假设下一个交易日按今天收盘价开盘、加滑点和手续费后现金最多能买的股数，`max_buy_price` 是对应的估计成交价 |
| `POST /api/replays/{id}/orders` | 下单，body 同 OrderIntent。卖出且会亏损时，返回 409 和 `reference`（历史参考），确认后带 `confirm_loss=true` 再提交 |
| `DELETE /api/replays/{id}/orders/{order_id}` | 撤单 |
| `POST /api/replays/{id}/advance` | `{mode: "DAY" \| "DAYS" \| "UNTIL_FILL", n?}`；返回新增的日线、成交、阻挡和账户 |
| `POST /api/replays/{id}/journal` | `{text}`，记在 today |
| `POST /api/replays/{id}/finish` | 结束并生成运行记录；返回三方对比和诊断，盲测时同时揭晓股票和日期 |

不变式：

- 重放的任何返回内容都不含 today 之后的日期。
- 盲测时 symbol、name 和真实日期都不返回；日期改为“第 N 天”。
- 每个日期都同时给出第几天 `t`（起点为第 1 天，起点前的历史为 0 和负数）；盲测时 `date` 为 null。
- 日线用真实价（不复权），起点前给 250 根。
- 只支持开盘价单和限价单；订单在下一个交易日生效，与回测相同。
- 推进到数据最后一天时自动结束，返回里带 `finish`。

错误码：`UNKNOWN_REPLAY`（404）、`REPLAY_FINISHED`（409）、`LOSS_SELL`（409，`error.reference` 为历史参考）、`ORDER_NOT_ACTIVE`（404）、`NO_OPEN_ORDERS`（400，推进到有成交为止但没有挂单）、`AT_END`（409）。

### 历史参考 `reference`

| 字段 | 内容 |
|---|---|
| `similar_drawdowns` | 截至 today 以前，这只股票出现过的同等幅度下跌次数 |
| `after_120d` / `after_250d` | 这些下跌之后 120、250 个交易日的涨跌分布（中位数、最好、最差） |
| `data_until` | 计算所用数据的最后一天，必须早于 today |
| `current_drawdown` / `level` | 今天相对一年内最高收盘价的回撤（用今天收盘价）；统计用的幅度，至少 5% |
| `episodes` | 每一次同等下跌：日期、当时回撤、之后 120 和 250 天的涨跌 |
| `explanation` | 白话总结 |

“同等幅度下跌”：后复权收盘价相对此前 250 个交易日最高收盘价的回撤第一次达到 level 记一次，回撤收窄到 level 一半以下后才开始数下一次。
