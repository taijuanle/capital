# 日线撮合与订单状态规则清单

用途：核对 `backend/engine/matcher.py` 和订单状态流转。每条规则对应 `tests/rules/` 中的测试。

参考：backtrader 提交 `b853d7c9`（GPL-3.0，只对照规则，不复制代码）。

## 1. 撮合价格

一根日线有开盘价 O、最高价 H、最低价 L、收盘价 C。滑点率为 s。

| 编号 | 订单 | backtrader（`brokers/bbroker.py`） | 本项目 |
|---|---|---|---|
| M1 | 开盘价买入 | `_try_exec_market`：按开盘价成交，滑点后不超过最高价 | 成交价 = min(O × (1+s), H)，按 0.01 取整（向上） |
| M2 | 开盘价卖出 | 同上，滑点后不低于最低价 | 成交价 = max(O × (1−s), L)，按 0.01 取整（向下） |
| M3 | 限价买入，限价 P | `_try_exec_limit`：`P >= O` 时按开盘价成交（滑点不超过 P）；否则 `P >= L` 时按 P 成交 | P ≥ O 时按 min(O × (1+s), P) 成交；否则 **L < P** 时按 P 成交。**L = P 不成交**（比 backtrader 严，见差异 D1） |
| M4 | 限价卖出，限价 P | `P <= O` 时按开盘价成交；否则 `P <= H` 时按 P 成交 | P ≤ O 时按 max(O × (1−s), P) 成交；否则 **H > P** 时按 P 成交；H = P 不成交 |
| M5 | 止损卖出，触发价 K | `_try_exec_stop`：`O <= K` 时按开盘价成交（跳空）；否则 `L <= K` 时按 K 成交 | 相同，并加滑点：跳空时为 max(O × (1−s), L)，盘中触发时为 max(K × (1−s), L) |
| M6 | 止盈卖出，目标价 G | backtrader 用限价卖单实现 | 等同 M4 |
| M7 | 同一天止损和止盈都满足 | 不处理（两个订单各自撮合） | 只执行止损，止盈订单当天不成交（宪章原则 III） |

## 2. 撮合顺序（本项目）

1. 除权除息。
2. 卖单：止损 → 开盘价卖单 → 限价卖单 / 止盈。
3. 买单：开盘价买单 → 限价买单。同类订单按下单先后撮合。

先卖后买，卖出得到的现金当天可用于买入。

## 3. 订单状态（`order.py`）

backtrader 的状态有 Created、Submitted、Accepted、Partial、Completed、Canceled、Expired、Margin、Rejected。

本项目简化为：

| 本项目 | 对应 backtrader | 说明 |
|---|---|---|
| SUBMITTED | Created / Submitted | 信号日收盘后下单 |
| ACTIVE | Accepted | 进入生效日 |
| FILLED | Completed（以及资金不足时被缩减的 Partial） | 一个订单最多一次成交 |
| EXPIRED | Expired | 有效期内未成交；止损、止盈单每天收盘后重挂，没触发就过期不记阻挡 |
| REJECTED | Rejected / Margin | 不够一手、资金计划已满、写法不合法 |
| CANCELLED | Canceled | 手动撤单（历史重放） |

## 4. 已知差异（对拍时要解释）

| 编号 | 差异 | 原因 |
|---|---|---|
| D1 | 限价单在最低价刚好等于限价时，backtrader 成交，本项目不成交 | 日线看不到排队情况，刚好碰到时大概率排不上，从严处理 |
| D2 | backtrader 没有涨跌停、T+1、一手的概念 | 对拍时选择不触发这些规则的日子，或在 backtrader 侧用自定义 sizer 和佣金模拟 |
| D3 | backtrader 默认 `coc=False`、`coo=False`，订单在下一根 K 线撮合 | 与本项目“信号次日执行”一致 |
