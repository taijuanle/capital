---

description: "股票回测模拟器第一版的任务清单"
---

# Tasks: 股票回测模拟器第一版

**Input**: `specs/001-backtest-v1/` 下的设计文档

**Prerequisites**: [plan.md](./plan.md)、[spec.md](./spec.md)、[research.md](./research.md)、[data-model.md](./data-model.md)、[contracts/](./contracts/)、[quickstart.md](./quickstart.md)

**Tests**: 宪章原则 IV 要求测试先行。每个阶段的测试任务排在实现任务之前，写完先确认失败。

**Organization**: 按用户故事分组；准备和基础阶段对应产品方案第 0 步。

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 可并行（不同文件，且不依赖未完成的任务）
- **[Story]**: 所属用户故事（US1–US8）
- 路径按 plan.md 的目录结构：后端 `backend/`，测试 `tests/`，前端 `frontend/`

---

## Phase 1: Setup（准备）

**Purpose**: 环境、骨架、配置、参考项目登记

- [x] T001 初始化 git 仓库，写 `.gitignore`（忽略 `data/`、`reference/*` 但保留 `reference/README.md`、`.venv/`、`node_modules/`、`frontend/dist/`、`*.duckdb`）
- [x] T002 用 `uv init` 生成根目录 `pyproject.toml`：Python 3.12，依赖按 plan.md Technical Context；pytest 配置 `pythonpath=["."]`、`testpaths=["tests"]`；建立 `backend/` 七个包和 `tests/` 各子目录的 `__init__.py`
- [x] T003 [P] 在 `pyproject.toml` 配置 ruff（行宽 100、导入排序）
- [x] T004 [P] 用 Vite 官方模板生成 `frontend/`（react-ts），按 shadcn 官方 Vite 步骤接入 Tailwind CSS 4 并执行 `shadcn init`
- [x] T005 [P] 在 `frontend/` 安装 lightweight-charts、react-router、@tanstack/react-query；在 `frontend/vite.config.ts` 把 `/api` 代理到 `http://127.0.0.1:8000`
- [x] T006 [P] 写 `reference/README.md` 登记表（仓库、提交号、参考文件、许可、用途、方式），并用 `scripts/clone_references.ps1` 浅克隆 research.md R13 列出的 7 个项目；不克隆 QuantsPlaybook
- [x] T007 [P] 建立 `THIRD_PARTY_NOTICES.md`，先列出将要复制改写的 vn.py、Qlib、akshare-one 及其许可全文出处
- [x] T008 [P] 按 contracts/config-files.md 写 `config/universe.yaml`（23 只股票 + 3 个基准）、`config/markets.yaml`、`config/fees.yaml`、`config/defaults.yaml`
- [x] T009 先写 `tests/unit/test_config.py`（缺字段、档位比例超限、未知板块都报错并指出位置），再实现 `backend/config.py`（pydantic 模型，加载并校验四个配置文件；费用和涨跌幅按日期分段取值）
- [x] T010 [P] 写 `tests/unit/test_layering.py`：扫描 `backend/` 的导入语句，检查 plan.md“分层依赖规则”表
- [x] T011 [P] 建立对拍环境 `tests/oracle/pyproject.toml`（Python 3.12，backtrader 1.9.78、rqalpha 6.5.1），不加入主依赖

**Checkpoint**: `uv sync`、`uv run pytest` 能运行（测试可为空）；`npm run dev` 能打开默认页面

---

## Phase 2: Foundational（基础：第 0 步技术验证）

**Purpose**: 数据层、市场规则、引擎骨架、历史视图、最小接口和 K 线页。所有用户故事都依赖本阶段。

### 规则清单

- [x] T012 [P] 读 `reference/rqalpha` 的 `deciders.py`、`price_validator.py`、`position_model.py`，写 `docs/rules/cn-trading-rules.md`（A 股费用、涨跌停、T+1、零股的中文规则清单，每条附出处）
- [x] T013 [P] 读 `reference/backtrader` 的 `bbroker.py`（`_try_exec_limit`、`_try_exec_stop`）和 `order.py`，写 `docs/rules/order-matching-rules.md`（日线撮合与订单状态的中文规则清单）

### 数据层

- [x] T014 [P] 写 `tests/unit/test_raw_store.py`：同一文件不可覆盖；路径为 `data/raw/{source}/{downloaded_at}/{symbol}_{kind}.csv`（data-model.md RawFile）
- [x] T015 实现 `backend/data/raw_store.py`
- [x] T016 [P] 实现 `backend/data/sources/baostock_source.py`：不复权日线（字段见 research.md R4）、复权因子、分红送股、peTTM 和 pbMRQ；返回统一字段的 DataFrame
- [x] T017 [P] 实现 `backend/data/sources/yfinance_source.py`：`auto_adjust=False` 日线和 actions（分红、拆股）
- [x] T018 [P] 写 `tests/unit/test_split_restore.py`：用英伟达 2024-06-05 至 06-13 的数据截取作为夹具（`tests/fixtures/nvda_2024_06.csv`，注明来源），验证 06-07 收盘还原为 1208.88 左右、06-10 为 121.79、成交量反向换算
- [x] T019 实现 `backend/data/clean.py`：字段统一；美股拆股还原（research.md R3）；计算 `adj_factor_back`、`adj_factor_fwd`；写 `source`、`downloaded_at`；校验 OHLC 大小关系、日期唯一、日期属于交易日历（data-model.md DailyBar.trade_status、DailyBar.adj_factor_back、DailyBar.source、DailyBar.downloaded_at）；输出 `data/clean/bars|actions|valuation/` 下的 Parquet（data-model.md CorporateAction.share_ratio、ValuationRecord.pe_ttm）
- [x] T020 [P] 写 `tests/unit/test_calendar.py`，实现 `backend/market/calendar.py`：XSHG、XNYS 从 2000-01-01 起（research.md R5）；`next_session`、`sessions_in_range`
- [x] T021 写 `tests/lookahead/test_history_view.py`：`HistoryView` 取不到 today 之后的数据；用截断数据构造的视图与完整数据的视图，在 today 及以前完全一致
- [x] T022 实现 `backend/data/repository.py`：读 Parquet、计算数据版本 SHA-256（data-model.md DataVersion）、提供 `HistoryView`（contracts/decision-source.md）
- [x] T023 实现 `backend/data/update.py`：`python -m backend.data.update --symbols ...`，只补缺失交易日，原始文件只增不改
- [x] T024 下载 600519.SH、300750.SZ、AAPL、NVDA，并在 `tests/fixtures/README.md` 登记夹具：从真实数据里找出并截取一字涨停日、开盘涨停但盘中打开的日子、一字跌停日、停牌日、除权除息日各一个，写明股票、日期和来源

### 市场规则

- [x] T025 [P] 写 `tests/rules/test_cn_price_limits.py`：涨停价按前收盘 × (1+幅度) 四舍五入到 0.01；创业板 2020-08-21 为 10%、2020-08-24 为 20%；ST 为 5%；一字涨停和开盘涨停的判断（research.md R6，用 T024 的夹具）
- [x] T026 [P] 写 `tests/rules/test_fees.py`：A 股小额成交收最低 5 元佣金；印花税 2023-08-25 卖出按 0.1%、2023-08-28 按 0.05%，买入不收；美股 100 股约 2.29 美元；富途 0.5% 上限和最低收费之和（data-model.md FeeSchedule）
- [x] T027 实现 `backend/market/base.py`、`backend/market/cn.py`、`backend/market/us.py`（data-model.md MarketRules.lot_size、MarketRules.settlement_days、MarketRules.limit_pct）
- [x] T028 实现 `backend/market/fees.py`

### 引擎骨架

- [x] T029 复制改写 vn.py 的 `object.py`、`constant.py` 为 `backend/engine/objects.py`、`backend/engine/constants.py`：保留需要的字段，加入 QuantitySpec、Lot、BlockedEvent、DailySnapshot（data-model.md Order.status、Order.quantity_spec、Lot.sellable_from、BlockedEvent.reason）；文件头写明出处，并更新 `THIRD_PARTY_NOTICES.md`
- [x] T030 [P] 写 `tests/rules/test_matcher_basic.py`：开盘价单按开盘价加滑点成交；限价买单在开盘价 ≤ 限价时按开盘价成交，否则最低价 < 限价时按限价成交，最低价 = 限价时不成交；开盘涨停时开盘价单不成交；一字涨停时限价单也不成交
- [x] T031 [P] 写 `tests/rules/test_t_plus_1.py`、`tests/rules/test_lot_size.py`：当天买入不可卖（A 股），美股可卖；分 3 批买入时每批分别计算可卖日期；不够一手不下单并记 `LESS_THAN_LOT`
- [x] T032 实现 `backend/engine/account.py`：现金、持仓批次、先进先出卖出、可卖数量、只读快照（data-model.md Lot.quantity、Lot.cost_price、Account.cash）
- [x] T033 实现 `backend/engine/matcher.py`：先支持 MARKET_OPEN 和 LIMIT；处理涨跌停、一手、可卖数量、现金检查，不成交时写阻挡记录
- [x] T034 实现 `backend/strategies/base.py`：`DecisionSource`、`DayContext`、`OrderIntent`（contracts/decision-source.md）
- [x] T035 实现 `backend/engine/engine.py`：按 plan.md“引擎每日循环”逐日推进；`step()`、`run()`；订单从下一交易日生效；有效期与过期
- [x] T036 写并通过 `tests/integration/test_step0_scale_in.py`：用固定脚本的决策来源在茅台上分 3 批买入，日期、价格、数量、费用与测试里手工算出的数值一致

### 最小接口与 K 线页

- [x] T037 实现 `backend/api/main.py` 和 `backend/api/routers/data.py`：`GET /api/stocks`、`GET /api/stocks/{symbol}/bars`（支持 `end` 参数和 `adjust=fwd`）（contracts/rest-api.md）
- [x] T038 [P] 实现 `frontend/src/components/charts/KChart.tsx`（lightweight-charts 5 蜡烛图，支持 `update()` 追加）和 `frontend/src/api/client.ts`
- [x] T039 实现 `frontend/src/pages/Step0Page.tsx`：选股票和起点，显示截至当前日期的 K 线，“下一天”按钮追加下一根

**Checkpoint**: 通过 quickstart.md 第 1 节——4 只股票有数据，一字涨停日没有买入，3 笔分批成交核对一致，K 线能逐日推进

---

## Phase 3: User Story 1 - 单股回测与买入持有对比（Priority: P1）🎯 MVP

**Goal**: 任选一只股票、一个经典策略和一段日期，按真实规则和费用回测，并与买入持有比较。

**Independent Test**: 茅台 2020-08-01 至最新，用双均线策略回测，能看到成交、资金曲线、和买入持有的对比；买入持有收益与区间涨幅一致（quickstart.md 第 2 节）。

### Tests for User Story 1

- [x] T040 [P] [US1] 写 `tests/rules/test_stop_take_profit.py`：止损跳空低开时按开盘价成交；同日止损和止盈都满足时只执行止损；止盈限价卖出规则（research.md R7）
- [x] T041 [P] [US1] 写 `tests/rules/test_limit_down_suspension.py`：一字跌停卖不出并顺延；停牌日不成交，持仓按停牌前收盘价估值
- [x] T042 [P] [US1] 写 `tests/rules/test_odd_lot.py`：卖出后剩下的零股只能一次卖完；部分卖出数量必须是 100 的整数倍（data-model.md Lot）
- [x] T043 [P] [US1] 写 `tests/rules/test_corporate_actions.py`：茅台某个除息日现金增加、股数不变；英伟达 2024-06-10 持股乘 10、成本除以 10；除权日资金曲线没有跳水（data-model.md CorporateAction.cash_dividend_per_share）
- [x] T044 [P] [US1] 写 `tests/rules/test_us_rules.py`：1 股为单位、当天可卖、没有涨跌停
- [x] T045 [P] [US1] 写 `tests/rules/test_range_edges.py`：起始日早于上市日时，从上市后第一个交易日开始并在 summary.notes 中提示；数据缺失的交易日被跳过并在 notes 中列出；区间内没有任何成交时仍返回买入持有，notes 写“没有触发任何交易”
- [x] T046 [P] [US1] 写 `tests/integration/test_buy_hold.py`：4 只股票的买入持有收益与区间涨幅（扣成本）之差 < 0.01 个百分点（SC-001）
- [x] T047 [P] [US1] 写 `tests/lookahead/test_indicator_truncation.py`：指标库中每个指标在截断数据上的值与完整数据上的同日值完全相同（SC-004）
- [x] T048 [P] [US1] 写 `tests/contract/test_backtests_api.py`：`POST /api/backtests`、`GET /api/runs/{id}` 的请求和返回字段符合 contracts/rest-api.md

### Implementation for User Story 1

- [x] T049 [US1] 在 `backend/engine/matcher.py` 加入 STOP、TAKE_PROFIT、跌停、停牌、过期处理
- [x] T050 [US1] 在 `backend/engine/account.py` 加入除权除息入账（现金分红、送转、拆股按比例调整批次）
- [x] T051 [US1] 在 `backend/engine/engine.py` 输出 DailySnapshot，并同时计算同区间买入持有的资金曲线（data-model.md DailySnapshot.benchmark_equity）
- [x] T052 [P] [US1] 实现 `backend/strategies/indicators.py`：登记机制和 close、sma、ema、rsi、atr、highest、lowest、benchmark_above_sma（TA-Lib，用后复权价，research.md R9）
- [x] T053 [US1] 实现 `backend/strategies/components.py`、`backend/strategies/rule_strategy.py`：把策略定义解释成 OrderIntent（contracts/strategy-definition.md）
- [x] T054 [P] [US1] 写 6 个经典策略定义：`backend/strategies/templates/classic_buy_hold.yaml`、`classic_dca.yaml`、`classic_ma_cross.yaml`、`classic_breakout.yaml`、`classic_rsi.yaml`、`classic_ma_market_filter.yaml`（判断逻辑参考 je-suis-tm，出处写在 guide.source）
- [x] T055 [P] [US1] 实现 `backend/analysis/metrics.py`：产品方案第 9 节的通用指标及白话解释，借助 QuantStats（data-model.md Metrics）
- [x] T056 [P] [US1] 实现 `backend/analysis/roundtrips.py`：按轮统计，加权平均成本（data-model.md RoundTrip.avg_cost、RoundTrip.max_floating_loss_pct、RoundTrip.longest_underwater_days）
- [x] T057 [US1] 实现 `backend/storage/db.py`、`backend/storage/runs.py`：DuckDB 表 `runs`，保存策略快照、配置快照、数据版本和结果（data-model.md Run.data_version、Run.config_snapshot）
- [x] T058 [US1] 实现 `backend/api/routers/backtests.py`、`backend/api/routers/strategies.py`（只读部分）、`backend/api/schemas.py`：`POST /api/backtests`、`GET /api/runs`、`GET /api/runs/{id}`、`POST /api/runs/{id}/rerun`、`GET /api/strategies`、`GET /api/strategies/{id}`
- [x] T059 [P] [US1] 实现 `frontend/src/components/metrics/MetricCards.tsx`（指标值 + 白话解释，策略与买入持有并排）
- [x] T060 [P] [US1] 实现 `frontend/src/components/trades/FillsTable.tsx`、`BlockedTable.tsx`、`RoundTripsTable.tsx`
- [x] T061 [P] [US1] 实现 `frontend/src/components/charts/EquityChart.tsx`（策略、买入持有、仓位）和 KChart 的买卖标记
- [x] T062 [US1] 实现 `frontend/src/pages/BacktestPage.tsx`：选股票、策略、区间、初始资金，运行后展示结果；并加入应用路由和导航 `frontend/src/App.tsx`
- [x] T063 [US1] 写对拍 `tests/oracle/test_vs_backtrader.py`：茅台、宁德时代用双均线和限价单策略，逐笔比较成交
- [x] T064 [US1] 写对拍 `tests/oracle/test_vs_rqalpha.py`：A 股费用、T+1 可卖数量、涨跌停阻挡；数据包不可用时只对拍费用函数（research.md R8）
- [x] T065 [US1] 写 `tests/oracle/REPORT.md`：列出每处差异及原因（SC-003）

**Checkpoint**: quickstart.md 第 2 节全部通过；US1 可以单独演示

---

## Phase 4: User Story 2 - “我的方法”模板与资金计划（Priority: P2）

**Goal**: 分批买入、分批卖出、保留底仓、资金计划拦截超额买入。

**Independent Test**: 五粮液上运行“我的方法（组合）”，能看到每档买入、每档卖出、剩余现金，以及被资金计划拦下的信号（quickstart.md 第 3 节）。

### Tests for User Story 2

- [x] T066 [P] [US2] 写 `tests/rules/test_quantity_spec.py`：AMOUNT、TARGET_PERCENT、POSITION_PERCENT 在成交当天按开盘状态换算并取整到一手；卖出使用 AMOUNT 时拒绝，原因为 INVALID_ORDER（data-model.md Order.quantity_spec）
- [x] T067 [P] [US2] 写 `tests/rules/test_fund_plan.py`：4 档用完后再买被拒绝，原因为 FUND_PLAN_EXHAUSTED；买入会让现金低于 10% 时缩减或拒绝，原因为 RESERVE_CASH；一轮清仓后档位重置（data-model.md FundPlan.tier_weights、FundPlan.reserve_cash_pct、FundPlan.base_on）
- [x] T068 [P] [US2] 写 `tests/rules/test_keep_base_position.py`：分批卖出后持仓不低于本轮最大持仓 × 底仓比例
- [x] T069 [P] [US2] 在 `tests/lookahead/test_indicator_truncation.py` 加入 drawdown_from_high、drop_in_days、pe_percentile、peak_profit_drawdown 的截断检查
- [x] T070 [P] [US2] 写 `tests/unit/test_pe_percentile.py`：PE 为负或为空的日子不计入样本；有效样本不足 250 个时条件不成立（research.md R10）

### Implementation for User Story 2

- [x] T071 [US2] 在 `backend/engine/matcher.py` 实现数量写法换算
- [x] T072 [US2] 实现 `backend/engine/fund_plan.py`，在撮合买单时接入检查
- [x] T073 [US2] 在 `backend/strategies/indicators.py` 加入 drawdown_from_high、drop_in_days、pe_percentile、profit_pct、peak_profit_drawdown；HistoryView 提供估值数据
- [x] T074 [US2] 在 `backend/strategies/components.py` 实现加仓 step 规则、分批卖出（每档触发一次）、回落止盈、保留底仓、FUND_PLAN_TIER 仓位
- [x] T075 [P] [US2] 写 7 个模板：`backend/strategies/templates/tpl_low_scale_in.yaml`、`tpl_valuation_low.yaml`、`tpl_crash_add.yaml`、`tpl_scale_out.yaml`、`tpl_trailing_tp.yaml`、`tpl_my_method.yaml`、`tpl_old_habit.yaml`（默认参数见产品方案第 7 节）
- [x] T076 [US2] 在 `backend/api/routers/backtests.py` 加入市场范围检查：美股使用估值模板时返回 400，并提示改用按价格判断的模板
- [x] T077 [US2] 在 `frontend/src/pages/BacktestPage.tsx` 加入参数面板（按策略定义的 params 生成）和资金计划使用情况展示（每档投入、剩余现金）

**Checkpoint**: “我的方法”在五粮液上最多买 4 档，现金始终 ≥ 10%，阻挡记录中有资金计划拦截

---

## Phase 5: User Story 3 - 交易习惯诊断与对比（Priority: P2）

**Goal**: 卖早、割肉、资金不足的诊断；卖出规则对比；资金分档对比。

**Independent Test**: 五粮液上的“我的旧习惯”诊断能列出卖早的日期和之后的最大涨幅、资金不足的日期（SC-008）。

### Tests for User Story 3

- [x] T078 [P] [US3] 写 `tests/unit/test_diagnostics.py`：用构造好的成交和价格序列，验证 max_rise_60/120/250（剩余天数不足时按实际天数并标注）、hold_to_end_diff、max_rebound、days_to_sell_price 为空（区间内未回到）、days_to_cost、资金不足次数（data-model.md SellDiagnostic.max_rise_60、SellDiagnostic.days_to_sell_price、SellDiagnostic.days_to_cost）
- [x] T079 [P] [US3] 写 `tests/integration/test_compare_exits.py`：三种卖出规则的买入成交完全相同
- [x] T080 [P] [US3] 写 `tests/integration/test_my_method_vs_old_habit.py`：茅台上两者的诊断都能输出具体日期（SC-008）

### Implementation for User Story 3

- [x] T081 [US3] 实现 `backend/analysis/diagnostics.py`（SellDiagnostic、RunDiagnostics），接入回测结果
- [x] T082 [US3] 实现 `backend/analysis/compare.py` 中的卖出规则对比、资金分档对比（1、3、5 档）
- [x] T083 [US3] 实现 `backend/api/routers/compare.py`：`POST /api/compare/exits`、`POST /api/compare/tiers`
- [x] T084 [P] [US3] 实现 `frontend/src/components/diagnostics/DiagnosticsPanel.tsx`：每笔卖出的诊断表和汇总，每项附白话解释
- [x] T085 [US3] 在 `frontend/src/pages/BacktestPage.tsx` 加入“卖出规则对比”“资金分档对比”两个标签页

**Checkpoint**: quickstart.md 第 3 节全部通过

---

## Phase 6: User Story 4 - 历史重放（Priority: P3）

**Goal**: 逐日手动练习，规则和费用与回测完全相同；亏损卖出前给出只用过去数据的历史参考。

**Independent Test**: 茅台从 2021-02-18 起重放 300 个交易日，手动买卖几次，结束后看到三方对比和诊断；过程中从不出现未来数据（quickstart.md 第 4 节）。

### Tests for User Story 4

- [x] T086 [P] [US4] 写 `tests/integration/test_replay_no_future.py`：每次推进后，接口返回的所有日期 ≤ today；盲测时不返回股票代码、名称和真实日期
- [x] T087 [P] [US4] 写 `tests/integration/test_replay_equals_backtest.py`：把某次回测的订单意图按日期手动提交给重放，成交逐笔相同（FR-026）
- [x] T088 [P] [US4] 写 `tests/lookahead/test_replay_reference.py`：历史参考的 data_until 早于 today；删掉 today 以后的数据，参考内容不变
- [x] T089 [P] [US4] 写 `tests/contract/test_replays_api.py`：contracts/rest-api.md 中历史重放的全部接口

### Implementation for User Story 4

- [x] T090 [US4] 实现 `backend/strategies/manual.py`（ManualSource）和引擎的 `cancel(order_id)`
- [x] T091 [US4] 实现 `backend/analysis/reference.py`：同等幅度下跌的历史统计，只用 today 以前的数据
- [x] T092 [US4] 实现 `backend/storage/replays.py`：表 `replay_sessions`；随机起点使用固定种子并保存（data-model.md ReplaySession.status、ReplaySession.blind、ReplaySession.orders）
- [x] T093 [US4] 实现 `backend/api/routers/replay.py`：创建、查询、下单（亏损卖出返回 409 和 reference）、撤单、推进（DAY、DAYS、UNTIL_FILL）、日记、结束（生成运行记录、三方对比和诊断）
- [x] T094 [P] [US4] 实现 `frontend/src/components/replay/OrderPanel.tsx`（开盘价单、限价单、三种数量写法）和 `LossConfirmDialog.tsx`
- [x] T095 [US4] 实现 `frontend/src/pages/ReplayPage.tsx`：K 线逐根追加、推进按钮、账户与挂单、日记、盲测、结束后的三方对比与诊断

**Checkpoint**: quickstart.md 第 4 节全部通过；推进一天 1 秒内刷新（SC-006）

---

## Phase 7: User Story 5 - 多策略、多股票对比（Priority: P3）

**Goal**: 一只股票对多个策略、一个策略对多只股票的结果表。

**Independent Test**: “我的方法” × 全部 A 股得到 12 行结果，含相对买入持有的差值和偏差提醒。

- [x] T096 [P] [US5] 写 `tests/integration/test_compare_stocks.py`：每只股票一行；上市晚于起始日的股票有标注；返回 bias_warning
- [x] T097 [US5] 在 `backend/analysis/compare.py` 实现多策略、多股票对比；在 `backend/api/routers/compare.py` 加入 `POST /api/compare/strategies`、`POST /api/compare/stocks`
- [x] T098 [US5] 实现 `frontend/src/pages/ComparePage.tsx`：可排序结果表，点击行打开完整结果，固定显示偏差提醒

**Checkpoint**: quickstart.md 第 5 节 US5 一行通过

---

## Phase 8: User Story 6 - 股票池与数据管理（Priority: P4）

**Goal**: 全部数据入库，检查报告，数据页可查看和增量更新。

**Independent Test**: 数据页显示 26 行状态；删掉本地某一天后更新，这一天被补回，其他数据的哈希不变。

### Tests for User Story 6

- [x] T099 [P] [US6] 写 `tests/unit/test_checks.py`：缺失交易日、OHLC 大小关系、非涨跌停日异常跳变、双源差异超过 0.5%、重复日期，各给一个用例（data-model.md DataCheckResult.check、DataCheckResult.severity）
- [x] T100 [P] [US6] 写 `tests/integration/test_incremental_update.py`：已是最新时不改动任何文件；删掉一天后只补这一天

### Implementation for User Story 6

- [x] T101 [P] [US6] 实现 `backend/data/sources/akshare_source.py`（A 股新浪、美股新浪，作为校验源）；参考 akshare-one 的统一字段和失败换源写法（复制改写，文件头注明出处）
- [x] T102 [US6] 复制改写 Qlib `scripts/check_data_health.py` 为 `backend/data/checks.py`，结果写入 DuckDB 表 `data_checks`；更新 `THIRD_PARTY_NOTICES.md`
- [x] T103 [US6] 下载全部 23 只股票和 3 个基准，运行检查，并在 `docs/data-check-notes.md` 中逐条解释 WARN（SC-010 计时）
- [x] T104 [US6] 在 `backend/api/routers/data.py` 加入 `GET /api/stocks/{symbol}/checks`、`POST /api/data/update`、`GET /api/data/update/{job_id}`；股票状态按 data-model.md DataCheckResult 的规则汇总
- [x] T105 [US6] 实现 `frontend/src/pages/DataPage.tsx`：股票列表、区间、来源、更新时间、状态，检查明细，更新按钮和进度

**Checkpoint**: quickstart.md 第 5 节 US6 一行通过

---

## Phase 9: User Story 7 - 规则表单（Priority: P4）

**Goal**: 表单组合买入、加仓、卖出、下单方式和资金计划，保存后与内置策略一样使用。

**Independent Test**: 复制“我的方法”，把卖出第一档改为 50%，保存后能在回测页选到并运行。

- [x] T106 [P] [US7] 写 `tests/unit/test_strategy_validation.py`：contracts/strategy-definition.md“校验规则”的每一条
- [x] T107 [P] [US7] 写 `tests/contract/test_strategies_api.py`：POST、PUT、DELETE 和 409 确认流程；内置策略不能删除
- [x] T108 [US7] 实现 `backend/strategies/validation.py` 和 `backend/storage/strategies.py`（表 `user_strategies`，data-model.md StrategyDefinition.version、StrategyDefinition.origin）
- [x] T109 [US7] 在 `backend/api/routers/strategies.py` 加入 POST、PUT、DELETE 和 `GET /api/indicators`
- [x] T110 [US7] 实现 `frontend/src/pages/RulesPage.tsx`：按部件分栏（环境、建仓、加仓、卖出、回落止盈、止损、底仓、下单方式、资金计划），条件下拉框来自指标库；支持从模板复制

**Checkpoint**: quickstart.md 第 5 节 US7 一行通过

---

## Phase 10: User Story 8 - 策略说明（Priority: P5）

**Goal**: 每个策略都有规则、适用行情、参数、来源四部分说明。

- [x] T111 [P] [US8] 写 `tests/unit/test_guides.py`：所有内置策略和模板的 guide 四项都不为空
- [x] T112 [US8] 补全 `backend/strategies/templates/*.yaml` 的 guide 内容
- [x] T113 [US8] 实现 `frontend/src/pages/GuidePage.tsx`，并从回测页、规则页链接过去

---

## Phase 11: Polish & Cross-Cutting Concerns

- [x] T114 写 `tests/integration/test_reproducible.py`：同一运行记录读取 10 次完全一致；rerun 在数据未变时结果相同（SC-009）
- [x] T115 [P] 写 `tests/integration/test_performance.py`：单股 6 年回测 < 5 秒（SC-005）
- [x] T116 [P] 写 Playwright 页面流程测试 `frontend/tests/e2e/backtest.spec.ts`、`replay.spec.ts`、`rules.spec.ts`
- [x] T117 让 `backend/api/main.py` 提供 `frontend/dist` 静态文件；写 `start.bat`（构建前端、启动后端、打开浏览器）
- [x] T118 [P] 页面视觉统一：按 frontend-design 技能检查配色、字体、间距；中文文案统一
- [x] T119 运行 code-review 技能审查全部代码，重点检查宪章原则 I、II、IV
- [x] T120 按 quickstart.md 从头到尾验证一遍；请使用者不看文档完成一次“选股票、选模板、改参数、运行、看诊断”并计时（SC-007）；更新 `docs/product-plan.md` 中与实现不一致的地方

---

## Dependencies & Execution Order

### Phase Dependencies

- Setup → Foundational → 各用户故事 → Polish
- Foundational 完成前，任何用户故事都不能开始

### User Story Dependencies

| 故事 | 依赖 |
|---|---|
| US1 | Foundational |
| US2 | US1（规则解释器、指标库、回测接口） |
| US3 | US2（诊断“我的方法”和“我的旧习惯”需要模板） |
| US4 | US1（引擎、指标）；用到 US3 的诊断，可先显示指标、诊断后补 |
| US5 | US1；需要全部股票数据，依赖 US6 的 T103 |
| US6 | Foundational；与 US1 之后的故事可以并行 |
| US7 | US2（部件齐全后表单才完整） |
| US8 | US2（模板齐全） |

### Within Each User Story

- 先写测试并确认失败，再实现
- 后端引擎和分析 → 接口 → 页面
- 每个阶段结束运行 `uv run pytest`，并做一次代码审查

### Parallel Opportunities

- Setup：T003–T008、T010、T011 可并行
- Foundational：T012/T013 规则清单、T014/T018/T020/T025/T026/T030/T031 测试、T016/T017 两个数据源可并行
- US1：T040–T048 测试全部可并行；T052、T054–T056、T059–T061 可并行
- US6 可以在 US1 完成后与 US2–US4 并行

---

## Parallel Example: User Story 1

```text
同时开始：
  T040 tests/rules/test_stop_take_profit.py
  T041 tests/rules/test_limit_down_suspension.py
  T042 tests/rules/test_odd_lot.py
  T043 tests/rules/test_corporate_actions.py
  T046 tests/integration/test_buy_hold.py
  T047 tests/lookahead/test_indicator_truncation.py

测试就位后同时开始：
  T052 backend/strategies/indicators.py
  T055 backend/analysis/metrics.py
  T056 backend/analysis/roundtrips.py
  T059–T061 前端组件
```

---

## Implementation Strategy

### MVP First

1. Phase 1 准备 + Phase 2 基础（第 0 步）：quickstart 第 1 节通过
2. Phase 3 US1：quickstart 第 2 节通过，并完成对拍
3. **停下来验证**：用茅台和英伟达各跑几个策略，人工核对

### Incremental Delivery

1. US2 + US3：针对三个老毛病的核心价值
2. US4：历史重放
3. US5、US6：对比和数据管理
4. US7、US8：规则表单和说明
5. Polish：一键启动、复现、性能、页面测试

每完成一个故事，都按 quickstart.md 对应小节验证后再继续。
