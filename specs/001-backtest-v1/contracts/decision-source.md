# Contract: 决策来源接口

代码策略、规则表单策略、手动下单都实现这个接口。引擎只通过它取得订单意图；决策来源不能修改账户（宪章原则 VI）。

## 接口

```python
class DecisionSource(Protocol):
    def on_start(self, ctx: StartContext) -> list[OrderIntent] | None: ...
    def on_day_close(self, ctx: DayContext) -> list[OrderIntent]: ...
    def on_fill(self, fill: Fill, ctx: DayContext) -> None: ...      # 可选
    def on_blocked(self, event: BlockedEvent, ctx: DayContext) -> None: ...  # 可选
```

- `on_start` 在区间第一个交易日开盘前调用一次。`StartContext` 含 `first_day`、`history`（只到前一个交易日；区间从数据第一天开始时为空）、`account`、`market`、`benchmark`。返回的订单在第一个交易日生效，相当于在前一天收盘后下单。买入持有靠它做到“首日开盘买入”。
- `on_day_close` 在每个交易日收盘后调用一次。返回的订单最早在下一个交易日生效。
- `on_fill` 和 `on_blocked` 在当天撮合后、`on_day_close` 之前调用，只用于决策来源更新自己的状态，例如记下已买到第几档。

## DayContext

| 成员 | 说明 |
|---|---|
| `today` | 当前交易日 |
| `history` | `HistoryView`，见下 |
| `account` | `AccountSnapshot`：现金、持仓数量、可卖数量、平均成本、总资产、仓位、资金计划状态（只读） |
| `open_orders` | 仍在有效期内的订单（只读） |
| `market` | 市场规则的只读信息：一手股数、是否 T+1 |

## HistoryView

- 只包含 `today` 及以前的数据。
- `bars(n=None)`：最近 n 根日线，含真实价和后复权价。
- `close_adj`、`high_adj`、`low_adj`：后复权序列。
- `valuation(n=None)`：A 股估值；美股返回空。
- `indicator(name, **params)`：从指标库计算，结果只到 `today`。
- `benchmark(symbol)`：基准指数截至 `today` 的数据。

不提供任何能取到 `today` 之后数据的方法。`tests/lookahead/` 用截断数据重跑，验证结果不变。

## OrderIntent

| 字段 | 说明 |
|---|---|
| side | `BUY`、`SELL` |
| order_type | `MARKET_OPEN`、`LIMIT`、`STOP`、`TAKE_PROFIT` |
| quantity | QuantitySpec，见 [data-model.md](../data-model.md) |
| limit_price / stop_price | 按需填写 |
| valid_days | 默认 1 |
| reason | 白话理由，显示在成交表里 |
| tier | 资金计划档位，可选 |

引擎收到后检查字段是否合法（例如卖出不能用 AMOUNT 写法）。不合法时拒绝订单，记入阻挡记录，原因为 `INVALID_ORDER`。

## 手动下单（历史重放）

`ManualSource` 实现同一个接口：

- `on_day_close` 返回用户在当天提交、尚未交给引擎的订单。
- 用户的撤单通过引擎的 `cancel(order_id)` 完成，不经过决策来源。
