# 借鉴登记表

参考项目按下表的提交号浅克隆在 `reference/` 下，只读不改，不提交到代码库。重新克隆：`powershell -ExecutionPolicy Bypass -File scripts/clone_references.ps1`。

方式说明（产品方案第 12.1 节）：

- **复制改写**：复制源码后按本项目结构修改，文件头注明出处，并登记在 `THIRD_PARTY_NOTICES.md`。
- **对照重写**：只读规则和设计，自己写；写完与原项目对拍。
- **复制设计**：只借用模块划分，不复制代码。

| 项目 | 提交号（2026-12-27） | 许可 | 参考文件 | 用途 | 方式 |
|---|---|---|---|---|---|
| [vnpy/vnpy](https://github.com/vnpy/vnpy) | `799f1db7` | MIT | `vnpy/trader/object.py`、`vnpy/trader/constant.py` | 订单、成交、持仓的数据结构和枚举 → `backend/engine/objects.py`、`constants.py` | 复制改写 |
| [mementum/backtrader](https://github.com/mementum/backtrader) | `b853d7c9` | GPL-3.0 | `backtrader/brokers/bbroker.py`（`_try_exec_limit`、`_try_exec_stop`）、`backtrader/order.py` | 日线撮合与订单状态 → `docs/rules/order-matching-rules.md`；对拍 | 对照重写 |
| [ricequant/rqalpha](https://github.com/ricequant/rqalpha) | `4384c20a` | 米筐自定义许可（个人非商业可用） | `rqalpha/mod/rqalpha_mod_sys_transaction_cost/deciders.py`、`rqalpha_mod_sys_risk/validators/price_validator.py`、`rqalpha_mod_sys_accounts/position_model.py`、`rqalpha_mod_sys_simulation/matcher/` | A 股费用、涨跌停、T+1 → `docs/rules/cn-trading-rules.md`；对拍 | 对照重写 |
| [fasiondog/hikyuu](https://github.com/fasiondog/hikyuu) | `4ff58046` | Apache-2.0 | `hikyuu_cpp/hikyuu/trade_sys/` | 规则部件划分 → `backend/strategies/components.py` | 复制设计 |
| [microsoft/qlib](https://github.com/microsoft/qlib) | `8a165037` | MIT | `scripts/check_data_health.py` | 数据检查 → `backend/data/checks.py` | 复制改写 |
| [zwldarren/akshare-one](https://github.com/zwldarren/akshare-one) | `8375f9d4` | MIT | `src/akshare_one/modules/` | 多数据源统一字段、失败换源 → `backend/data/sources/` | 复制改写 |
| [je-suis-tm/quant-trading](https://github.com/je-suis-tm/quant-trading) | `611b73f2` | Apache-2.0 | 各策略脚本 | 经典策略的判断逻辑 → `backend/strategies/templates/classic_*.yaml` | 复制改写为规则格式 |

## 按公开文献实现（没有代码可借鉴）

| 策略 | 文献 | 实现 |
|---|---|---|
| MACD 金叉死叉 `classic_macd.yaml` | Gerald Appel（1979）提出的 MACD；默认参数 12、26、9 | 指标用 TA-Lib `MACD`；DIF 上穿 DEA 买入、DIF 在 DEA 下方卖出 |
| 布林带超跌反弹 `classic_bollinger.yaml` | John Bollinger《Bollinger on Bollinger Bands》（2001） | 指标用 TA-Lib `BBANDS`（总体标准差）；收盘价低于下轨买入、高于中轨卖出 |
| RSRS 择时 `classic_rsrs.yaml` | 光大证券金融工程研报《基于阻力支撑相对强度（RSRS）的市场择时》（2017 年 5 月） | 按研报公式自己实现（最高价对最低价回归的斜率标准分，N = 18、M = 600、阈值 ±0.7）；停牌日不参与计算 |

quant-trading 的 `Bollinger Bands Pattern Recognition backtest.py` 做的是 W 底形态识别，`MACD Oscillator backtest.py` 实际是双均线，都没有采用。

## 不克隆、不读取

- **hugo2046/QuantsPlaybook**：许可禁止 Anthropic 及其 AI 系统使用。开发时不让 AI 读取其代码；RSRS 等研报策略按研报原文公式实现。
- **Backtesting.py**（AGPL-3.0）：只参考结果页的指标清单和图表排布，不复制代码，也不需要克隆。
