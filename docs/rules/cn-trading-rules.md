# A 股交易规则清单

用途：核对 `backend/market/` 和 `backend/engine/` 的 A 股规则。每条规则对应 `tests/rules/` 中的测试。

参考：RQAlpha 提交 `4384c20a`（对照重写，不复制代码）。

## 1. 费用

| 编号 | 规则 | 出处 | 本项目 |
|---|---|---|---|
| F1 | 佣金 = 成交金额 × 佣金率，不足最低佣金时按最低佣金收取；买卖都收 | `rqalpha_mod_sys_transaction_cost/deciders.py` `StockTransactionCostDecider._calc_commission` | 相同。RQAlpha 按订单累计最低佣金（一个订单多次部分成交只收一次最低佣金）。本项目一个订单最多一次成交，按单笔计算结果相同 |
| F2 | 印花税只在卖出时收取：2023-08-28 前 0.1%，之后 0.05% | 同上 `STOCK_PIT_TAX_CHANGE_DATE = datetime(2023, 8, 28)`、`_update_tax_rate` | 相同；日期取自 `config/fees.yaml` |
| F3 | 过户费 | RQAlpha 未单独计算 | 本项目按成交金额 0.001% 双向收取（`config/fees.yaml`），对拍时要扣掉这部分差异 |
| F4 | RQAlpha 默认佣金率 0.0008 | 同上 `self.commission_rate = 0.0008` | 本项目默认万分之 2.5；对拍时把 RQAlpha 的 `commission_multiplier` 设为 0.3125，使费率一致 |

## 2. 涨跌停

| 编号 | 规则 | 出处 | 本项目 |
|---|---|---|---|
| L1 | 涨停价、跌停价由前收盘价和涨跌幅算出 | RQAlpha 从数据包直接读取 `limit_up` / `limit_down` | 自行计算：前收盘 × (1 ± 幅度)，四舍五入到 0.01 元；幅度按板块、ST、交易日期取 `config/markets.yaml` |
| L2 | 成交价达到涨停价时不能买入，达到跌停价时不能卖出（容差一个价位） | `rqalpha/utils/price_limits.py` `reaches_limit_up`：`price >= limit_up - tick_size + tolerance`；`matcher/base.py` `match()` 第 2 步 | 买入成交价必须低于涨停价；卖出成交价必须高于跌停价 |
| L3 | 开盘价单在开盘价达到涨停价时被拒绝 | `matcher/base.py` 非限价单分支 `OrderRejected` | 不成交，记 `LIMIT_UP`；有效期内的订单不会因此撤销，下一交易日继续尝试（开盘价单有效期默认 1 天，到期记 `EXPIRED`） |
| L4 | 限价单价格超出涨跌停范围时，下单即被拒绝 | `rqalpha_mod_sys_risk/validators/price_validator.py` | 本项目的限价单在信号日下单、次日生效，下单时还不知道次日的涨跌停价；改为在成交日检查：超出当天涨跌停范围的限价按涨跌停价处理，且仍受 L2 约束 |
| L5 | 一字涨停（最高 = 最低 = 涨停价）全天无法买入 | 由 L2 推出 | 相同 |
| L6 | 开盘涨停但盘中打开过（最低价 < 涨停价）时，限价买单可能按限价成交 | 由 L2 和限价撮合推出 | 限价 < 涨停价且最低价 < 限价时按限价成交 |
| L7 | 上市首日、股改复牌首日等不设涨跌幅 | RQAlpha 数据包当天的 `limit_up` / `limit_down` 不是按前收盘 ± 幅度算出的值 | 当天最高价高于算出的涨停价、或最低价低于算出的跌停价时，视为当天不设涨跌幅。是否设涨跌幅在开盘前已公布，不算用到未来信息。与 RQAlpha 对拍时发现（`tests/oracle/REPORT.md`） |

## 3. T+1 与持仓

| 编号 | 规则 | 出处 | 本项目 |
|---|---|---|---|
| T1 | 可卖数量 = 总持仓 − 今日买入 − 已冻结 | `rqalpha_mod_sys_accounts/position_model.py` `closable`、`sellable` | 按批次记录 `sellable_from`（买入日的下一个交易日），可卖数量为已到可卖日的批次之和；挂着的卖单占用的数量从可卖数量中扣除 |
| T2 | 除息：平均成本减去每股分红，分红在派息日入账 | `position_model.py` `_handle_dividend_book_closure`、`_handle_dividend_payable` | 现金分红在除息日入账（A 股除息日与派息日通常为同一天）；持仓成本不调整，收益按现金计入。美股派息日通常晚于除息日几周，第一版同样在除息日入账，并在结果页说明 |
| T3 | 送转、拆股：数量 × 比例，按四舍五入取整；平均成本 ÷ 比例 | `position_model.py` `_handle_split`（`ROUND_HALF_UP`） | 相同；按批次分别调整 |
| T4 | 买入数量按一手取整，资金不足时按可买的最大整手数成交 | `matcher/base.py` `_resolve_open_fill` | 相同；一手都买不起时拒绝，记 `INSUFFICIENT_CASH` |

## 4. 其他

| 编号 | 规则 | 本项目 |
|---|---|---|
| O1 | 卖出数量须为 100 股整数倍，余下不足 100 股的零股只能一次性卖出 | 部分卖出时向下取整到 100 股；如果取整后为 0 但有零股，只允许一次卖完全部持仓 |
| O2 | 停牌日不能交易 | 当天的订单不成交，记 `SUSPENDED`；持仓按停牌前收盘价估值 |
| O3 | 新股上市前 5 个交易日不设涨跌幅 | 第一版不允许在这 5 天交易，记 `NOT_LISTED` |
