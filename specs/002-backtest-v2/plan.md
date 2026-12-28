# Implementation Plan: 股票回测模拟器第二版

**Branch**: `002-backtest-v2` | **Date**: 2026-12-28 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/002-backtest-v2/spec.md`；产品方案 `docs/product-plan.md` v0.6

## Summary

在第一版的引擎、数据和页面上增加五块：参数稳健性网格、报告和表格导出、美股按公告日期计算的市盈率、三个新择时策略、回测页自定义费用；另把 BaoStock 的指数判断改为读配置。

技术路线：

- 不改引擎的撮合和记账。网格、导出都是在接口层组织多次回测或读取运行记录。
- 美股估值在数据层算好，写成和 A 股同样的估值文件；指标层的“估值分位”不需要区分市场。
- 新策略只是新指标加新模板，走第一版的规则解释器。
- 自定义费用在准备回测时生成一张新的费率表交给引擎，引擎本身不变。

实测结论见 [research.md](./research.md)：SEC 财报可访问，按公告日期算出的市盈率与 Yahoo 一致（差 0.1% 以内），拆股前后连续。

## Technical Context

**Language/Version**: 后端 Python 3.12；前端 TypeScript 5 + React 19（Vite）——与第一版相同

**Primary Dependencies**: 与第一版相同，不新增依赖。SEC 接口用标准库 `urllib` 下载；报告用标准库拼接 HTML 和 SVG。

**Storage**:

- `data/raw/sec/`：SEC 原始 JSON，只增不改。
- `data/clean/fundamentals/US/`：清洗后的每股收益申报记录。
- `data/clean/valuation/US/`：美股每日估值。
- 运行记录表新增 `ROBUSTNESS` 类型，表结构不变。

**Testing**: 同第一版。新增：美股估值的手算核对和截断测试、新指标的数值和截断测试、网格与单独回测一致性测试、报告内容与运行记录一致性测试、自定义费用的成交核对。

**Target Platform / Project Type**: 同第一版。

**Performance Goals**: 100 个组合的网格 60 秒内完成（SC-001）；报告生成 2 秒内。

**Constraints**: 同第一版；SEC 请求带 User-Agent、每秒不超过 10 次。

**Scale/Scope**: 9 只美股的财报；网格最多 200 组合 × 3 次引擎运行。

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| 原则 | 本计划的做法 | 结论 |
|---|---|---|
| I 数据真实可追溯 | SEC 原始 JSON 原样保存；每个估值值带所用财报的期末日和公告日；核对源（Yahoo）差异进检查报告；台积电、伯克希尔不给数字而给原因 | 通过 |
| II 不偷看未来 | 财报从公告日之后的第一个交易日起生效；同一期间只用当时已公告的版本；拆股只换算到当天；新指标和美股估值都有截断测试；网格的前后两段各自独立回测 | 通过 |
| III 规则和成本从严 | 引擎规则不变；自定义费用只开放佣金类和滑点，监管类费用不可改；改过的费用写进结果说明 | 通过 |
| IV 测试先行与对拍 | 每个新指标先写数值测试（TA-Lib、numpy 独立计算）和截断测试；美股估值先写手算样例；网格先写“当前格 = 单独回测”测试 | 通过 |
| V 借鉴优先，许可合规 | MACD、布林带用 TA-Lib；RSRS 按光大研报原文公式实现，不读取 QuantsPlaybook；来源写进说明页和 `reference/README.md` | 通过 |
| VI 分层清晰，一个引擎 | 估值计算在 `data` 层；新指标在 `strategies`；网格和导出在 `api` 层组织，报告渲染在 `analysis` 层只读运行记录；页面只显示后端结果 | 通过 |
| VII 结果可复现 | 网格整体存一条运行记录；自定义费用存进请求和配置快照；报告只读运行记录、不重算 | 通过 |
| VIII 说人话，永远有参照 | 网格每格都是相对买入持有；最好组合旁固定显示“事后挑选”提醒；逐年表现同列买入持有；报告带偏差提醒 | 通过 |

没有违反项，无需填写复杂度说明。

**Phase 1 设计后复查**：data-model.md 的估值记录带 `eps_filed`（原则 I、II）；网格记录保存全部组合和前后两段结果（原则 VII）；rest-api.md 的费用接口区分可改与固定字段（原则 III）。复查结论仍为通过。

## Project Structure

### Documentation (this feature)

```text
specs/002-backtest-v2/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── rest-api.md
│   ├── strategy-definition.md
│   └── config-files.md
├── checklists/
│   └── requirements.md
└── tasks.md
```

### Source Code（只列新增和改动）

```text
backend/
├── config.py                     StockConfig.cik / valuation_note；sec_user_agent；FeeTable.with_overrides
├── data/
│   ├── raw_store.py              save_bytes / read_bytes（原样保存 JSON）
│   ├── sources/sec_source.py     新增：下载 companyfacts
│   ├── sources/baostock_source.py  指数判断改为由调用方传入
│   ├── fundamentals.py           新增：解析每股收益申报、按公告日计算每日 TTM 每股收益和市盈率
│   ├── update.py                 美股行情更新后更新财报和估值
│   └── checks.py                 美股估值与 Yahoo 核对
├── strategies/
│   ├── indicators.py             macd、bollinger、rsrs、pb_percentile；估值类按数据可用性限制
│   └── templates/                classic_rsrs.yaml、classic_bollinger.yaml、classic_macd.yaml；valuation_low 改为 ALL
├── analysis/
│   ├── robustness.py             新增：网格展开、汇总、相邻格、前后两段排名、逐年表现
│   └── report.py                 新增：由运行记录生成 HTML（含 SVG）和 CSV
└── api/
    ├── backtest_service.py       fees 覆盖；估值可用性检查；指标起始说明
    ├── robustness_service.py     新增：后台网格任务
    └── routers/                  robustness、runs 导出、fees；stocks 增加估值字段
frontend/src/
├── pages/BacktestPage.tsx        费用设置；导出按钮
├── components/compare/RunComparisons.tsx   新增“参数稳健性”标签页
├── components/robustness/        新增：网格表、汇总、前后两段、逐年表
└── pages/DataPage.tsx            估值覆盖列
```

**Structure Decision**: 沿用第一版七层结构，不新增包；`analysis/report.py` 只接收运行记录的字典，不依赖引擎和接口层。

## 实施顺序

| 阶段 | 内容 | 对应用户故事 |
|---|---|---|
| 准备 | 配置字段、费率覆盖、指数判断读配置 | FR-023、US5 的基础 |
| US1 | 参数稳健性 | P1 |
| US2 | 报告和表格导出 | P2 |
| US3 | 美股估值 | P2 |
| US4 | RSRS、布林带、MACD | P3 |
| US5 | 回测页自定义费用 | P3 |
| 收尾 | 产品方案更新、quickstart 全流程、代码审查 | — |

## Complexity Tracking

无违反项。
