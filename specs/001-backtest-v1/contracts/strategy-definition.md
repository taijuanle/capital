# Contract: 策略定义格式

内置策略、“我的方法”模板和用户规则都用这个格式保存：

- 内置策略和模板存为 `backend/strategies/templates/*.yaml`。
- 用户规则以 JSON 存入 DuckDB。

部件划分参照 Hikyuu 的交易系统部件（Apache 2.0，复制设计），每个部件对应规则表单的一栏。

## 结构

```yaml
id: tpl.my_method
name: 我的方法（组合）
origin: TEMPLATE            # BUILTIN | TEMPLATE | USER
market_scope: ALL           # CN | US | ALL
version: 1

params:                     # 可调参数，表单里显示；条件中用 ${名字} 引用
  drawdown_entry: {label: 开始建仓的回撤, type: percent, default: 0.30, min: 0.05, max: 0.8}
  drawdown_step:  {label: 每再跌多少加一档, type: percent, default: 0.10}
  lookback_years: {label: 高点回看年数, type: int, default: 3}

environment: []             # 市场环境过滤，全部满足才允许建仓，例如大盘在 200 日均线上

entry:                      # 建仓（第 1 档）
  all:
    - {indicator: drawdown_from_high, params: {years: ${lookback_years}}, op: ">=", value: ${drawdown_entry}}

add:                        # 加仓（第 2 档起）；每档触发一次
  rule: step                # step：比上一档买入价再跌 step；conditions：自定义条件；
                            # indicator_step：indicator 指标比上一档下单时再低 step（估值分位加仓用）；
                            # schedule：按 every（MONTH | WEEK）每个周期尝试一次，建仓也按周期（定投用）
  step: ${drawdown_step}
  any_extra:                # 额外的加仓条件，满足任一即可；用上穿保证同一次暴跌只加一档
    - {indicator: drop_in_days, params: {days: 5}, op: cross_above, value: 0.15}

exit:                       # 分批卖出；按顺序各触发一次
  - {when: {indicator: profit_pct, op: ">=", value: 0.30}, sell: {kind: POSITION_PERCENT, value: 0.3333}}
  - {when: {indicator: profit_pct, op: ">=", value: 0.60}, sell: {kind: POSITION_PERCENT, value: 0.5}}
  - {when: {indicator: profit_pct, op: ">=", value: 1.00}, sell: {kind: POSITION_PERCENT, value: 1.0}}

trailing_take_profit:       # 回落止盈，可为空
  activate_profit: 0.30
  drawdown_from_peak: 0.15

stop_loss: null             # 止损，可为空；我的方法默认不设
                            # 例：{kind: LOSS_PCT, value: 0.1}：每天收盘后挂止损单，触发价 = 平均成本 × (1 − 0.1)

keep_base_position: 0.0     # 保留底仓比例；卖出时持仓不低于“本轮最大持仓 × 该比例”

reentry: true               # false：第一轮卖到空仓后不再建仓（单独看卖出规则的模板用）

order:                      # 下单方式
  type: MARKET_OPEN         # MARKET_OPEN | LIMIT
  limit_offset: 0.0         # LIMIT 时：买入限价 = 信号日收盘价 × (1 + 偏移)，卖出限价 = × (1 − 偏移)
  valid_days: 1

sizing:                     # 每档买多少
  kind: FUND_PLAN_TIER      # FUND_PLAN_TIER | AMOUNT | TARGET_PERCENT | SHARES | INITIAL_PERCENT
                            # INITIAL_PERCENT：每次按初始资金的 value 比例买入（定投用）；钱不够时不再下单

fund_plan:
  tiers: 4
  tier_weights: [0.225, 0.225, 0.225, 0.225]
  reserve_cash_pct: 0.10
  base_on: EQUITY_AT_ROUND_START

guide:                      # 说明页
  rule: 股价比近 3 年最高点跌 30% 时买第一档……
  market_fit: 适合长期向上、阶段性大跌的优质股票；在一路下跌、基本面变坏的股票上会越买越亏
  params_text: ……
  source: 使用者自己的交易方法，见 docs/product-plan.md 第 3 节
```

## 判断顺序

每天收盘后判断一次；有未完成的订单时当天不再下单。

- 空仓：环境过滤和建仓条件都满足时买第 1 档。`entry` 为空表示无条件建仓。
- 持仓：回落止盈 → 分批卖出（按顺序，前一步没触发时不看后面的步）→ 都没有卖出时，判断加仓并挂止损单。
- 一轮从空仓买入开始，到再次空仓结束；分批卖出进度、档位、本轮最高盈利每轮重置。
- 某一步卖出不足一手被拒时，记一条阻挡记录，这一步视为已处理，不再每天重复下单。
- 买入（建仓或加仓）因资金计划用完、保留现金、现金不足或不足一手被拒时，记一条阻挡记录；之后股价比这次信号日收盘价再跌一档（加仓规则为 step 时用 step，否则 10%）才再试。定投按周期尝试，不受此限。
- 资金计划的档位用完后，加仓信号照常下单，由撮合按“资金计划已用完”拒绝，用来统计“想补仓却没钱”的次数。

## 条件

`{indicator, params, op, value}`：

- `op` 取 `>`、`>=`、`<`、`<=`、`cross_above`、`cross_below`。
- `value` 可以是数值、`${参数}`，或另一个指标 `{indicator, params}`。
- `all` 表示全部满足，`any` 表示满足任一。

## 第一版指标库

| 名称 | 含义 | 来源 |
|---|---|---|
| `close` | 收盘价（后复权） | 数据 |
| `sma`, `ema` | 均线 | TA-Lib |
| `rsi` | 相对强弱 | TA-Lib |
| `atr` | 平均真实波幅 | TA-Lib |
| `highest`, `lowest` | N 日最高、最低 | TA-Lib MAX/MIN |
| `drawdown_from_high` | 相对近 N 年最高收盘价的回撤 | 自定义 |
| `drop_in_days` | 近 N 日累计跌幅 | 自定义 |
| `pe_percentile` | 当天 PE 在近 N 年有效 PE 中的分位；仅 A 股 | 自定义，见 research R10 |
| `profit_pct` | 当前收盘价相对平均持仓成本的盈利 | 账户快照 |
| `peak_profit_drawdown` | 盈利从本轮最高点回落的幅度 | 账户快照 + 历史 |
| `benchmark_above_sma` | 基准指数是否在 N 日均线上方 | TA-Lib |

新指标在 `backend/strategies/indicators.py` 登记名称、参数、说明和适用市场后，会自动出现在规则表单里。

## 校验规则（保存时检查）

- `exit`、`trailing_take_profit`、`stop_loss` 全部为空：提示“只会买不会卖”，用户确认后才能保存。
- `fund_plan.tier_weights` 之和 + `reserve_cash_pct` > 1：拒绝。
- `tier_weights` 的长度必须等于 `tiers`。
- 使用 `pe_percentile` 的规则，`market_scope` 必须为 `CN`。
- 参数值超出 `min`、`max` 时拒绝。
