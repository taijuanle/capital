---

description: "股票回测模拟器第二版的任务清单"
---

# Tasks: 股票回测模拟器第二版

**Input**: `specs/002-backtest-v2/` 下的设计文档

**Prerequisites**: [plan.md](./plan.md)、[spec.md](./spec.md)、[research.md](./research.md)、[data-model.md](./data-model.md)、[contracts/](./contracts/)、[quickstart.md](./quickstart.md)

**Tests**: 宪章原则 IV 要求测试先行。每个阶段的测试任务排在实现任务之前，写完先确认失败。

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 可并行（不同文件，且不依赖未完成的任务）
- **[Story]**: 所属用户故事（US1–US5）

---

## Phase 1: Setup（准备）

- [x] T001 先在 `tests/unit/test_config.py` 加用例：美股 `cik` 必须是 10 位数字、`cik` 与 `valuation_note` 不能同时出现、`sec_user_agent` 必填；再在 `backend/config.py` 加 `StockConfig.cik`、`StockConfig.valuation_note`、`UniverseConfig.sec_user_agent`、`SourceConfig.fundamentals`
- [x] T002 按 contracts/config-files.md 更新 `config/universe.yaml`：9 只美股写 `cik`，台积电、伯克希尔 B 写 `valuation_note`；加 `sec_user_agent`、`fundamentals: sec`；同步 `specs/001-backtest-v1/contracts/config-files.md` 的引用说明
- [x] T003 先写 `tests/unit/test_baostock_index.py`（指数由调用方判断，`000300.SH` 走指数字段，个股走个股字段），再把 `backend/data/sources/baostock_source.py` 的 `INDEX_SYMBOLS` 改为构造参数 `is_index`，`backend/data/update.py` 按 `board: INDEX` 传入（FR-023）
- [x] T004 先写 `tests/unit/test_fee_overrides.py`（覆盖值作用于所有分段、不允许的字段报错、负数和上限报错、空覆盖等于默认），再实现 `backend/config.py` 的 `FeeTable.with_overrides(market, overrides)` 和 `EDITABLE_FEES`、`FIXED_FEES`、上限常量

**Checkpoint**: 全部测试通过；数据页更新沪深 300 正常

---

## Phase 2: User Story 1 - 参数稳健性 (Priority: P1)

**Goal**: 对 1–2 个参数做网格，给出跑赢占比、相邻格、前后两段检验、逐年表现

**Independent Test**: quickstart.md 第 1 节

### Tests for User Story 1

- [x] T005 [P] [US1] 写 `tests/unit/test_robustness.py`：轴展开（整数参数取整去重、当前值并入、超过 200 报错）、汇总占比和四分位、相邻格（二维上下左右、一维左右）、前后两段排名、逐年表现（首尾不满一年标天数、全年空仓收益 0）
- [x] T006 [P] [US1] 写 `tests/integration/test_robustness.py`：五粮液 / 我的方法的 2×2 小网格，当前参数那一格的总收益、相对买入持有与单独回测完全一致（SC-002）；前后两段的回测区间不重叠且合起来覆盖全区间；结果存为 ROBUSTNESS 记录，重新读取一致
- [x] T007 [P] [US1] 写 `tests/contract/test_robustness_api.py`：提交返回 202 和 job_id；轮询到 DONE 后 run_id 可读；组合超限 400 `TOO_MANY_COMBINATIONS`；未知参数 400 `BAD_AXIS`；已有任务时 409 `BUSY`

### Implementation for User Story 1

- [x] T008 [US1] 实现 `backend/analysis/robustness.py`：`expand_axes`、`summarize`、`neighbors`、`halves_rank`、`yearly`（只用结果数据，不依赖引擎）
- [x] T009 [US1] 实现 `backend/api/robustness_service.py`：后台线程逐组合运行全区间、前半段、后半段三次引擎（只算网格需要的指标），记录进度，完成后存 ROBUSTNESS 运行记录；同一时间只跑一个
- [x] T010 [US1] 实现 `backend/api/routers/robustness.py` 并在 `main.py` 注册（contracts/rest-api.md“参数稳健性”）
- [x] T011 [US1] 前端：`frontend/src/api/client.ts` 加类型和接口；`frontend/src/components/robustness/` 下实现参数轴选择、进度、网格表（按相对买入持有着色、当前格高亮）、汇总、前后两段、逐年表；在 `RunComparisons.tsx` 加“参数稳健性”标签页
- [x] T012 [US1] 测量 100 个组合的耗时（SC-001），写进 research.md R7；超过 60 秒时先优化再继续

**Checkpoint**: quickstart.md 第 1 节通过

---

## Phase 3: User Story 2 - 报告和表格导出 (Priority: P2)

**Goal**: 运行记录导出为离线 HTML 报告和 CSV

**Independent Test**: quickstart.md 第 2 节

### Tests for User Story 2

- [x] T013 [P] [US2] 写 `tests/unit/test_report.py`：报告包含设置、费率、数据版本、全部指标、每笔成交、阻挡记录、诊断、说明和偏差提醒；不含 `<script`、`http://`、`https://` 外部引用；同一记录两次生成除导出时间外相同；文字经过转义
- [x] T014 [P] [US2] 写 `tests/contract/test_export_api.py`：report 返回 html 附件和文件名；fills、equity、rows 的 CSV 以 BOM 开头、列名中文、行数与记录一致；不支持的类型 400 `NOT_EXPORTABLE`

### Implementation for User Story 2

- [x] T015 [US2] 实现 `backend/analysis/report.py`：`render_html(record)`（样式内联；资金曲线、价格与买卖点、仓位用 SVG）、`to_csv(record, table)`；ROBUSTNESS 记录渲染网格和检验，REPLAY 记录加交易日记和三方对比
- [x] T016 [US2] 在 `backend/api/routers/backtests.py` 加 `GET /runs/{id}/report` 和 `GET /runs/{id}/export`
- [x] T017 [US2] 前端：回测结果、重放结束页、对比结果、稳健性结果上加导出按钮

**Checkpoint**: quickstart.md 第 2 节通过

---

## Phase 4: User Story 3 - 美股估值 (Priority: P2)

**Goal**: 9 只美股按公告日期计算每日市盈率，估值类条件和模板对美股开放

**Independent Test**: quickstart.md 第 3 节

### Tests for User Story 3

- [x] T018 [P] [US3] 在 `tests/fixtures/` 存苹果、英伟达的 SEC 每股收益申报片段（从实际下载的 JSON 截取，注明来源和下载日期）
- [x] T019 [P] [US3] 写 `tests/rules/test_us_valuation.py`：手算 3 只股票各 3 个日期（含英伟达 2024-06-07 / 06-10 拆股前后、一份财报公告当天与下一天、更正申报）的 TTM 每股收益和市盈率（SC-004）；第四季度由年报减前三季；四季合计亏损时无值；四季不连续时无值
- [x] T020 [P] [US3] 在 `tests/lookahead/` 加美股估值截断测试：截断行情和财报到第 k 天重算，前 k 天的估值不变；以及 `pe_percentile` 在美股上的截断测试（SC-005）
- [x] T021 [P] [US3] 写 `tests/contract/test_valuation_api.py`：`/api/stocks` 的估值字段；台积电运行估值低位建仓返回 400 `NO_VALUATION` 和原因；苹果的卖出规则对比含“估值回到高位再卖”

### Implementation for User Story 3

- [x] T022 [US3] `backend/data/raw_store.py` 加 `save_bytes`、`read_bytes`、`list_json`；实现 `backend/data/sources/sec_source.py`（带 User-Agent、限速、失败抛出带原因的错误）
- [x] T023 [US3] 实现 `backend/data/fundamentals.py`：解析 companyfacts 为申报记录；`daily_valuation(bars, actions, filings)` 按 research.md R2、R4 计算每日 `eps_ttm`、`pe_ttm`、`eps_period_end`、`eps_filed`
- [x] T024 [US3] `backend/data/update.py`、`backend/api/data_service.py`：有 `cik` 的美股在行情之后下载财报（同一天已下载过就复用）、写 `fundamentals` 和 `valuation`；财报失败只影响估值，消息里写原因
- [x] T025 [US3] `backend/data/checks.py` 加 `check_valuation`：与 yfinance `trailingPE` 比较，超过 10% 为 WARN；写进检查报告
- [x] T026 [US3] 指标与策略：`pe_percentile` 改为按数据可用性限制；新增 `pb_percentile`（只有 A 股）；`tpl_valuation_low.yaml` 改为 ALL；`backtest_service.prepare` 在没有估值数据时返回 `NO_VALUATION`；`analysis/compare.py` 的卖出规则改为 `needs_valuation`
- [x] T027 [US3] 接口与前端：`/api/stocks` 加估值字段；数据页显示估值起始日、最近财报日或原因；卖出规则对比按 `has_valuation` 显示
- [x] T028 [US3] 下载 9 只美股财报并重算估值，运行检查，结果写进 research.md R5

**Checkpoint**: quickstart.md 第 3 节通过

---

## Phase 5: User Story 4 - 新策略 (Priority: P3)

**Goal**: RSRS 择时、布林带均值回归、MACD

**Independent Test**: quickstart.md 第 4 节

### Tests for User Story 4

- [ ] T029 [P] [US4] 在 `tests/unit/test_indicators.py` 加 `macd`、`bollinger`、`rsrs`、`pb_percentile` 的数值测试：MACD、布林带与 pandas 按公式独立计算的结果一致；RSRS 在抽样日期上与 `numpy.polyfit` 逐日回归一致；`test_every_indicator_has_a_value_test` 自动覆盖新指标
- [ ] T030 [P] [US4] 在 `tests/lookahead/` 的指标截断测试中加入新指标
- [ ] T031 [P] [US4] 写 `tests/integration/test_new_strategies.py`：宁德时代上三个策略各抽 3 笔成交，信号日的指标值满足说明页的条件、成交在下一个交易日（SC-007）；RSRS 的结果说明写明信号起始日

### Implementation for User Story 4

- [ ] T032 [US4] 在 `backend/strategies/indicators.py` 实现 `macd`、`bollinger`、`rsrs`
- [ ] T033 [US4] 写 `backend/strategies/templates/classic_rsrs.yaml`、`classic_bollinger.yaml`、`classic_macd.yaml`（含说明四部分和来源）；在 `reference/README.md` 登记来源
- [ ] T034 [US4] `RuleStrategy` 记录买入条件第一次可以判断的日期；晚于区间开始时，结果说明写“指标从某日起才有值，此前不会产生信号”

**Checkpoint**: quickstart.md 第 4 节通过

---

## Phase 6: User Story 5 - 自定义费用 (Priority: P3)

**Goal**: 回测页修改佣金类费用和滑点

**Independent Test**: quickstart.md 第 5 节

### Tests for User Story 5

- [ ] T035 [P] [US5] 写 `tests/contract/test_fees_api.py`：`GET /api/fees` 字段；带 `fees` 的回测每笔佣金按新费率；结果说明列出改动；不允许的字段和超限 400 `BAD_FEES`；重算、卖出规则对比、资金分档对比、网格使用同一费率（SC-008）

### Implementation for User Story 5

- [ ] T036 [US5] `backend/api/backtest_service.py`：`BacktestRequest.fees`，`Setup.fees`，`run_engine` 用 `Setup.fees`，配置快照记录实际费率，结果说明列改动；`compare_service`、`robustness_service` 传递 `fees`
- [ ] T037 [US5] 加 `GET /api/fees`；回测、对比、网格接口接受 `fees`
- [ ] T038 [US5] 前端：回测页可折叠的“交易费用”区（可改字段为输入框、固定字段只显示）；`RunComparisons` 的请求带上 `fees`；重新打开记录时回填

**Checkpoint**: quickstart.md 第 5 节通过

---

## Phase 7: Polish

- [ ] T039 [P] 更新 Playwright 测试：参数稳健性跑一个 2×2 网格；导出报告链接可下载；费用改动后能运行
- [ ] T040 [P] 更新 `docs/product-plan.md`：第二版已完成的内容、美股只有市盈率、网格上限等
- [ ] T041 运行 code-review 技能审查第二版改动，重点检查宪章原则 I、II、IV；修复发现的问题
- [ ] T042 按 quickstart.md 从头到尾验证一遍
