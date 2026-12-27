# Implementation Plan: 股票回测模拟器第一版

**Branch**: `001-backtest-v1` | **Date**: 2026-12-27 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-backtest-v1/spec.md`；产品方案 `docs/product-plan.md` v0.5

## Summary

做一个本机运行的网页工具：用真实历史日线，按 A 股和美股的真实交易规则与费用，回测单只股票上的策略和“我的方法”模板，并能在历史行情里逐日手动练习。

技术路线：

- 自建一个日线逐日推进的回测引擎，回测和历史重放共用。
- 市场规则、费用、股票池全部放在配置文件里。
- 策略、规则表单、手动下单三种决策来源共用一个接口。
- 结果分析单独一层，包含针对“卖早、割肉、满仓”的交易习惯诊断。
- 后端 FastAPI 提供 JSON 接口，前端 React 页面调用。

第 0 步的实测结论（见 [research.md](./research.md)）：

- 依赖在 Python 3.12 上全部可以安装。
- Yahoo 在本机网络可以访问。
- BaoStock 的 PE、PB 从上市首日就有数据。
- yfinance 即使关闭复权，价格仍按拆股调整过，需要按拆股记录还原成真实成交价。

## Technical Context

**Language/Version**: 后端 Python 3.12（uv 管理，已装 3.12.14）；前端 TypeScript 5 + React 19（Vite）

**Primary Dependencies**:

- 后端：FastAPI、uvicorn、pydantic 2、pandas、pyarrow、duckdb、baostock、akshare、yfinance、exchange_calendars、TA-Lib（`ta-lib` 0.8.4 Windows 安装包）、quantstats、pyyaml
- 前端：react-router、@tanstack/react-query、shadcn/ui + Tailwind CSS 4、lightweight-charts 5
- 对拍（单独环境）：backtrader 1.9.78、rqalpha 6.5.1

**Storage**:

- `data/raw/`：原始下载文件，按来源和下载日期存放，只增不改。
- `data/clean/`：清洗后的 Parquet，回测只读这里。
- `data/capital.duckdb`：数据检查结果、运行记录、用户规则、重放会话。

**Testing**:

- 后端：pytest。
  - `tests/rules`：每条交易规则的核对测试，用真实历史日子做例子。
  - `tests/unit`：单元测试。
  - `tests/contract`：接口契约测试。
  - `tests/integration`：端到端回测。
  - `tests/oracle`：与 backtrader、RQAlpha 对拍。
- 前端：Playwright 做页面流程测试。页面不含计算逻辑（原则 VI），第一版不单独写组件测试。

**Target Platform**: Windows 10/11 本机；Chrome 或 Edge 浏览器访问 `http://127.0.0.1`

**Project Type**: Web 应用（本地后端 + 前端）

**Performance Goals**:

- 单股 6 年日线回测 5 秒内出结果（SC-005）。
- 历史重放每推进一天，1 秒内刷新画面（SC-006）。
- 全量下载 30 分钟内完成，增量更新 2 分钟内完成（SC-010）。

**Constraints**:

- 只监听本机地址，不联网交易，不处理实时行情。
- 引擎中不得使用未固定种子的随机数。
- 不偷看未来，有专门的截断测试守住。
- 人民币和美元账户分开。

**Scale/Scope**:

- 1 位使用者。
- 23 只股票加 3 个基准，约 11 万行日线。
- 6 个页面，第一版每次回测持有一只股票。

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| 原则 | 本计划的做法 | 结论 |
|---|---|---|
| I 数据真实可追溯 | 原始文件按来源和下载日期存放、只增不改；清洗记录带来源和下载日期；不插值补齐；双源差异超过 0.5% 进检查报告。美股的真实成交价由“拆股调整价 × 之后各次拆股比例”还原，属于确定的换算，不是编造，换算方法写在 research.md | 通过 |
| II 不偷看未来 | 策略只能通过“截至今天”的历史视图取数，视图外的数据拿不到；信号在下一交易日执行；估值分位只用当天及以前的数据；每个指标和条件都有截断测试；重放的历史参考同样只用当天以前的数据 | 通过 |
| III 规则和成本从严 | A 股一手、T+1 按批、涨跌停按当天前收盘和当天适用幅度计算、停牌、零股；费用按交易日期取当时的规定；同日止损止盈先算止损；刚好碰到限价不成交 | 通过 |
| IV 测试先行与对拍 | 任务清单中每条规则先写测试；`tests/oracle` 与 backtrader 对拍订单成交，与 RQAlpha 对拍 A 股费用和 T+1；买入持有核对列入每步完成条件 | 通过 |
| V 借鉴优先，许可合规 | 第 0 步建立 `reference/README.md` 与 `THIRD_PARTY_NOTICES.md`；vn.py、Qlib、akshare-one 复制改写；backtrader、RQAlpha 只对照重写，并装在单独的对拍环境；不读取 QuantsPlaybook | 通过 |
| VI 分层清晰，一个引擎 | 七层对应 `backend/` 下的七个包，分层依赖由测试检查；重放调用同一个引擎；三种决策来源实现同一个接口，只返回订单意图，不碰账户 | 通过 |
| VII 结果可复现 | 运行记录保存全部输入、配置快照和数据文件的内容哈希；重新打开时直接读取保存的结果，并可选择按原输入重算比对 | 通过 |
| VIII 说人话，永远有参照 | 指标定义附白话解释，由后端统一返回；每个结果都附买入持有；涉及股票池整体的页面固定显示偏差提醒 | 通过 |

没有违反项，无需填写复杂度说明。

**Phase 1 设计后复查**：

- [data-model.md](./data-model.md) 中的持仓批次、阻挡记录、运行记录、数据版本字段，覆盖了原则 I、III、VII。
- [contracts/](./contracts/) 中的决策来源接口只能返回订单意图，覆盖了原则 VI。
- 历史视图接口只按日期截断取数，覆盖了原则 II。

复查结论仍为通过。

## Project Structure

### Documentation (this feature)

```text
specs/001-backtest-v1/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── rest-api.md             接口层：网页调用的 JSON 接口
│   ├── decision-source.md      引擎与决策来源之间的接口
│   ├── strategy-definition.md  规则表单和模板保存的格式
│   └── config-files.md         股票池、市场规则、费用配置文件格式
├── checklists/
│   └── requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
capital/
├── pyproject.toml              uv 项目，Python 3.12；pytest 配置
├── uv.lock
├── start.bat                   双击启动：构建好的前端由后端一并提供，并打开浏览器
├── config/
│   ├── universe.yaml           股票池和基准
│   ├── markets.yaml            A 股、美股的交易单位、涨跌停分档和生效日期、交易日历代码
│   ├── fees.yaml               两个市场的费用，按生效日期分段
│   └── defaults.yaml           初始资金、默认区间、模板默认参数
├── backend/
│   ├── config.py               读取并校验配置
│   ├── data/                   数据层
│   │   ├── sources/            baostock、akshare、yfinance 适配器，输出统一字段
│   │   ├── raw_store.py        原始文件只增不改
│   │   ├── clean.py            清洗、还原美股真实价格、计算复权因子
│   │   ├── checks.py           数据检查（借鉴 Qlib check_data_health）
│   │   ├── repository.py       读 Parquet，提供按日期截断的历史视图
│   │   └── update.py           增量更新
│   ├── market/                 市场规则层
│   │   ├── base.py             市场规则接口
│   │   ├── cn.py               A 股：一手、T+1、涨跌停、零股
│   │   ├── us.py               美股
│   │   ├── fees.py             按日期取费率并计算
│   │   └── calendar.py         exchange_calendars 封装
│   ├── engine/                 回测引擎层
│   │   ├── objects.py          订单、成交、持仓批次等（借鉴 vn.py object.py）
│   │   ├── constants.py        方向、订单类型、状态、阻挡原因（借鉴 vn.py constant.py）
│   │   ├── account.py          现金、持仓批次、可卖数量、除权除息入账
│   │   ├── matcher.py          日线撮合：开盘价单、限价单、止损、止盈
│   │   ├── fund_plan.py        资金计划：分档、保留现金、超额拦截
│   │   └── engine.py           逐日推进；回测和重放共用
│   ├── strategies/             决策来源层
│   │   ├── base.py             决策来源接口、上下文
│   │   ├── indicators.py       指标库登记（TA-Lib 和自定义：回撤、估值分位等）
│   │   ├── components.py       规则部件：环境、建仓、加仓、卖出、止损、止盈、仓位
│   │   ├── rule_strategy.py    把规则定义解释成决策
│   │   ├── templates/          “我的方法”模板和 6 个经典策略的规则定义
│   │   └── manual.py           手动下单（历史重放）
│   ├── analysis/               结果分析层
│   │   ├── metrics.py          指标与白话解释（借助 QuantStats）
│   │   ├── roundtrips.py       交易轮次
│   │   ├── diagnostics.py      交易习惯诊断
│   │   └── compare.py          卖出规则对比、资金分档对比、多策略多股票表
│   ├── storage/                运行记录、用户规则、重放会话（DuckDB）
│   └── api/                    接口层（FastAPI）
│       ├── main.py
│       ├── schemas.py
│       └── routers/            data、backtests、compare、strategies、replay
├── frontend/                   Vite React TypeScript 项目
│   ├── src/
│   │   ├── pages/              DataPage、BacktestPage、ComparePage、RulesPage、ReplayPage、GuidePage
│   │   ├── components/         ui（shadcn）、charts（K 线、资金曲线）、metrics、trades
│   │   ├── api/                接口调用与类型
│   │   └── lib/
│   └── tests/e2e/              Playwright
├── tests/
│   ├── rules/                  每条交易规则的核对测试
│   ├── unit/
│   ├── contract/
│   ├── integration/
│   ├── lookahead/              删掉未来数据、过去结果不变的截断测试
│   ├── fixtures/               测试用的小段真实数据（从 data/clean 截取，注明来源）
│   └── oracle/                 对拍：单独的 pyproject，装 backtrader 和 rqalpha
├── data/                       本地数据，不提交
├── reference/                  克隆的参考项目，只读，不提交
│   └── README.md               借鉴登记表（提交）
├── docs/
│   ├── product-plan.md
│   └── rules/                  从参考项目摘出的中文规则清单
└── THIRD_PARTY_NOTICES.md
```

**Structure Decision**:

- 采用“后端 + 前端”结构。后端是一个 uv 项目，源码在 `backend/`，按宪章原则 VI 分成七层，每层一个包。
- 测试统一放在根目录 `tests/`；页面测试放在 `frontend/tests/e2e/`。
- 对拍工具装在 `tests/oracle/` 自己的环境里，不进入主依赖。这样 backtrader（GPL）、rqalpha 不会被主程序引用，依赖也不会相互冲突。

## 分层依赖规则

| 包 | 可以依赖 | 不可以依赖 |
|---|---|---|
| `data` | `config` | 其他所有层 |
| `market` | `config` | `data` 以外的层；只接收价格和日期，不直接读数据文件 |
| `engine` | `market`、`config` | `strategies`、`analysis`、`api` |
| `strategies` | `engine.objects`（只读的订单意图和账户快照）、`engine.constants`、`engine.interfaces`（`DecisionSource`、`DayContext`）、`data.repository`（历史视图） | `engine.account` 的写操作、`api` |
| `analysis` | `engine.objects` | `engine` 的撮合、`strategies`、`api` |
| `storage` | `engine.objects`、`analysis` 的结果类型 | `api` |
| `api` | 以上全部 | — |

`tests/unit/test_layering.py` 扫描导入语句，检查上表。

## 引擎每日循环

```text
对每个交易日 t：
  1. 除权除息：t 是除权除息日时，调整现金、持股数和持仓批次成本
  2. 撮合：用 t 的开高低收处理所有挂单（开盘价单 → 限价单 → 止损止盈），
     逐单检查涨跌停、停牌、一手、T+1 可卖、现金、资金计划；不成交的写阻挡记录
  3. 估值：按 t 收盘价计算持仓市值、资金曲线、仓位
  4. 决策：把“截至 t 的历史视图”和账户快照交给决策来源，收到订单意图，
     最早在 t+1 生效
  5. 过期：限价单到期未成交的，标记过期并写阻挡记录
```

- 回测：循环跑完整个区间。
- 历史重放：每次调用推进 1 天（或 N 天、或推进到有成交为止），决策来源换成手动下单，其余完全相同。

## 实施顺序

与产品方案第 14 节一一对应，详细任务见 tasks.md：

| 阶段 | 内容 | 对应用户故事 |
|---|---|---|
| 准备 | uv 环境、前端骨架、参考项目登记与克隆、配置文件 | — |
| 基础 | 数据层（4 只股票）、市场规则、引擎骨架、历史视图、K 线能逐日推进 | 第 0 步 |
| US1 | 全部订单类型、两个市场规则和费用、除权除息、6 个经典策略、单股回测页、对拍 | 第 1、2、4 步 |
| US2 | 资金计划、分批买卖、“我的方法”模板 | 第 3 步 |
| US3 | 交易习惯诊断、卖出规则对比、资金分档对比 | 第 3 步 |
| US4 | 历史重放 | 第 5 步 |
| US5 | 策略对比页 | 第 4 步 |
| US6 | 全量数据、检查报告、数据页 | 第 1、4 步 |
| US7 | 规则表单 | 第 5 步 |
| US8 | 策略说明页 | 第 4 步 |

## Complexity Tracking

无违反项。
