export type Market = "CN" | "US"

export interface Stock {
  symbol: string
  name: string
  market: Market
  board: string
  role: "UNIVERSE" | "BENCHMARK"
  first_date: string | null
  last_date: string | null
  updated_at: string | null
  status: "OK" | "CHECK" | "UNAVAILABLE"
  source: string | null
  checked_at: string | null
  verify_source: string | null
  verify_note: string | null
  /** 未解释的 WARN 和 ERROR 条数 */
  issues: number
  /** 有没有市盈率：A 股来自 BaoStock，美股由 SEC 财报算出 */
  has_valuation: boolean
  valuation_from: string | null
  /** 美股：估值用到的最近一份财报的公告日 */
  valuation_latest_filed: string | null
  /** 没有估值数据的原因（台积电、伯克希尔 B） */
  valuation_note: string | null
}

/** 某一天的市盈率和它用的财报（美股才有财报字段） */
export interface ValuationDay {
  date: string
  pe_ttm: number | null
  pb_mrq: number | null
  eps_ttm: number | null
  eps_period_end: string | null
  eps_filed: string | null
  method: string
  note: string | null
}

export interface DataCheck {
  date: string
  check:
    | "MISSING_DAY"
    | "OHLC_ORDER"
    | "ABNORMAL_JUMP"
    | "SOURCE_DIFF"
    | "DUPLICATE"
    | "VALUATION_DIFF"
  severity: "INFO" | "WARN" | "ERROR"
  detail: Record<string, unknown>
  explanation: string | null
}

export interface UpdateJob {
  job_id: string
  status: "RUNNING" | "DONE"
  done: number
  total: number
  messages: string[]
}

export interface Bar {
  date: string
  open: string
  high: string
  low: string
  close: string
  volume: number | null
  trade_status: string
}

export class ApiError extends Error {
  code: string
  status: number
  /** error 里除 code、message 以外的内容，例如亏损卖出时的 reference */
  detail: Record<string, unknown>
  constructor(status: number, code: string, message: string, detail: Record<string, unknown> = {}) {
    super(message)
    this.status = status
    this.code = code
    this.detail = detail
  }
}

export interface ParamDef {
  label: string
  type: "int" | "float" | "percent" | "choice"
  default: number | string
  min: number | null
  max: number | null
  choices: string[] | null
}

export interface StrategySummary {
  id: string
  name: string
  origin: "BUILTIN" | "TEMPLATE" | "USER"
  market_scope: "CN" | "US" | "ALL"
  version: number
  params: Record<string, ParamDef>
  summary: string
  /** 用到的估值数据：pe 市盈率、pb 市净率 */
  needs_valuation: ("pe" | "pb")[]
}

export interface StrategyGuide {
  rule: string
  market_fit: string
  params_text: string
  source: string
}

export interface StrategyDetail {
  definition: Record<string, unknown>
  resolved: Record<string, unknown>
  guide: StrategyGuide
}

export interface IndicatorParam {
  name: string
  label: string
  type: "int" | "float" | "percent" | "choice"
  default: number | string
  min: number | null
  max: number | null
  choices: string[]
}

export interface Indicator {
  name: string
  label: string
  explanation: string
  params: IndicatorParam[]
  /** 用到哪项估值数据：pe 市盈率（A 股和部分美股）、pb 市净率（只有 A 股） */
  needs_valuation: "pe" | "pb" | null
  /** state 只有当天一个值，不能用上穿、下穿 */
  kind: "series" | "state"
  unit: string
}

export interface Metric {
  key: string
  label: string
  value: number | string | null
  unit: string
  explanation: string
}

export interface EquityRow {
  date: string
  equity: string
  buy_hold_equity: string | null
  position_pct: number
  cash: string
  quantity: number
  close: string
  avg_cost: string | null
}

export interface FillRow {
  fill_id: string
  order_id: string
  date: string
  side: "BUY" | "SELL"
  price: string
  quantity: number
  amount: string
  fees: Record<string, string>
  slippage_cost: string
  cash_after: string
  reason: string | null
  tier: number | null
}

export interface BlockedRow {
  date: string
  order_id: string
  reason: string
  reason_text: string
  detail: string
  requested_quantity: number | null
  actual_quantity: number | null
}

export interface RoundTripRow {
  round_id: number
  start_date: string
  end_date: string | null
  fills: string[]
  avg_cost: string | null
  buy_cost: string
  dividends: string
  pnl: string
  pnl_pct: number
  max_floating_loss_pct: number
  longest_underwater_days: number
}

export interface MarkerRow {
  date: string
  side: "BUY" | "SELL"
  price: string
  quantity: number
  text: string
}

export interface TierUseRow {
  tier: number
  date: string
  amount: string
}

/** 资金计划和各轮每档实际投入；策略没有资金计划时为 null */
export interface FundPlanSummary {
  tiers: number
  tier_weights: number[]
  reserve_cash_pct: number
  base_on: "EQUITY_AT_ROUND_START" | "INITIAL_CASH"
  rounds: TierUseRow[][]
  blocked: { FUND_PLAN_EXHAUSTED: number; RESERVE_CASH: number }
}

export interface RiseWindow {
  value: number | null
  days: number
  /** 卖出后剩余交易日不足窗口长度，按实际天数算 */
  partial: boolean
}

export interface SellDiagnosticRow {
  fill_id: string
  date: string
  price: string
  quantity: number
  reason: string
  is_loss: boolean
  avg_cost: string | null
  max_rise: Record<"60" | "120" | "250", RiseWindow>
  hold_to_end_diff: string | null
  max_rebound: number | null
  days_to_sell_price: number | null
  days_to_cost: number | null
}

export interface DiagnosticItem {
  label: string
  value: number | string | null
  unit: string
  explanation: string
  dates?: string[]
}

export interface Diagnostics {
  sells: SellDiagnosticRow[]
  summary: Record<string, DiagnosticItem>
}

export interface BacktestResult {
  summary: { start_effective: string | null; end: string | null; notes: string[] }
  metrics: { strategy: Metric[]; buy_hold: Metric[] }
  equity: EquityRow[]
  fills: FillRow[]
  blocked: BlockedRow[]
  round_trips: RoundTripRow[]
  diagnostics: Diagnostics
  fund_plan: FundPlanSummary | null
  markers: MarkerRow[]
}

export interface CompareRequest {
  symbol: string
  base_strategy_id: string
  start?: string
  end?: string
  params?: Record<string, number | string>
  initial_cash?: string
  fees?: FeeOverrides
}

/** 本次覆盖的费率 {字段: 数值字符串}，只含可改字段 */
export type FeeOverrides = Record<string, string>

export interface MarketFees {
  /** 现行默认费率 */
  rates: Record<string, string | boolean>
  editable: string[]
  /** 可改字段的上限；null 表示只要求不小于 0 */
  limits: Record<string, string | null>
  /** 由规定决定、只显示的费用 */
  fixed: string[]
  labels: Record<string, string>
  /** 按生效日期分段的完整费率 */
  segments: ({ from: string } & Record<string, string | boolean>)[]
}

export interface CompareRow {
  run_id: string
  label: string
  metrics: Metric[]
  vs_buy_hold: number | null
  notes: string[]
  buy_count: number
  sell_count: number
  avg_buy_price: string | null
  diagnostics: Record<string, number | string | null>
  /** 多股票对比 */
  symbol?: string
  market?: Market
  start_effective?: string | null
  /** 上市晚于起始日，从首个有数据的交易日开始 */
  late_start?: boolean
  /** 多策略对比 */
  strategy_id?: string
}

export interface CompareResult {
  parent_run_id: string
  rows: CompareRow[]
  bias_warning: string
  skipped?: string[]
  note?: string
}

export interface BacktestRequest {
  symbol: string
  strategy_id: string
  start?: string
  end?: string
  params?: Record<string, number | string>
  initial_cash?: string
  fees?: FeeOverrides
}

export interface Run {
  run_id: string
  kind: string
  created_at: string
  symbol: string
  strategy_id: string
  strategy_name: string
  request: BacktestRequest & { initial_cash: string }
  /** 每只用到的股票一组数据文件的校验值，重跑时用来判断数据是否变过 */
  data_version: Record<string, Record<string, string>>
  engine_version: string
  result: BacktestResult
}

async function request<T>(path: string, init?: RequestInit) {
  const res = await fetch(`/api${path}`, init)
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    const { code, message, ...detail } = body?.error ?? {}
    throw new ApiError(res.status, code ?? "HTTP_ERROR", message ?? res.statusText, detail)
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

function del<T>(path: string) {
  return request<T>(path, { method: "DELETE" })
}

function get<T>(path: string, params?: Record<string, string | number | undefined>) {
  const query = new URLSearchParams()
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v !== undefined && v !== "") query.set(k, String(v))
  }
  const qs = query.toString()
  return request<T>(`${path}${qs ? `?${qs}` : ""}`)
}

function post<T>(path: string, body: unknown, method: "POST" | "PUT" = "POST") {
  return request<T>(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

/** 重放里的日期：t 为第几天（起点为第 1 天，之前的历史为 0 和负数）；盲测时 date 为 null */
export interface ReplayDay {
  t: number
  date: string | null
}

export type ReplayBar = Omit<Bar, "date"> & ReplayDay

export interface QuantityInput {
  kind: "SHARES" | "AMOUNT" | "TARGET_PERCENT" | "POSITION_PERCENT"
  value: string
}

export interface ReplayOrderInput {
  side: "BUY" | "SELL"
  order_type: "MARKET_OPEN" | "LIMIT"
  quantity: QuantityInput
  limit_price?: string
  valid_days?: number
  reason?: string
  confirm_loss?: boolean
}

export interface ReplayOrderRow {
  order_id: string
  created_on: string | null
  created_t: number
  side: "BUY" | "SELL"
  order_type: "MARKET_OPEN" | "LIMIT" | "STOP" | "TAKE_PROFIT"
  quantity: { kind: QuantityInput["kind"]; value: string }
  limit_price: string | null
  valid_days: number
  status: "SUBMITTED" | "ACTIVE" | "FILLED" | "CANCELLED" | "EXPIRED" | "REJECTED"
  reason: string
  filled_quantity: number
}

export type ReplayFillRow = Omit<FillRow, "date"> & { date: string | null; t: number }
export type ReplayBlockedRow = Omit<BlockedRow, "date"> & { date: string | null; t: number }

export interface ReplayAccount {
  cash: string
  quantity: number
  sellable: number
  avg_cost: string | null
  close: string
  market_value: string
  equity: string
  position_pct: number
  initial_cash: string
  pnl: string
  pnl_pct: number
  buy_hold_equity: string | null
  buy_hold_pct: number | null
  /** 假设下一个交易日按今天收盘价开盘，加滑点和手续费后现金最多能买的股数 */
  max_buy_quantity: number
  max_buy_price: string
}

export interface ExitVariant {
  id: string
  label: string
  /** 需要估值数据：所选股票没有市盈率时不显示 */
  needs_valuation: boolean
}

export interface RunListItem {
  run_id: string
  kind: string
  created_at: string
  symbol: string
  start: string | null
  end: string | null
  strategy_id: string
  strategy_name: string
  total_return: number | null
  vs_buy_hold: number | null
  max_drawdown: number | null
}

export interface GridAxisInput {
  param: string
  from: number
  to: number
  step: number
}

export interface GridJob {
  job_id: string
  status: "RUNNING" | "DONE" | "FAILED"
  done: number
  total: number
  run_id?: string
  message?: string
}

export interface GridHalf {
  total_return: number | null
  vs_buy_hold: number | null
  fills: number
}

export interface GridRow {
  params: Record<string, number>
  is_current: boolean
  total_return: number | null
  vs_buy_hold: number | null
  max_drawdown: number | null
  round_trips: number
  no_money: number
  fills: number
  first_half?: GridHalf
  second_half?: GridHalf
}

export interface GridBrief {
  params: Record<string, number>
  total_return: number | null
  vs_buy_hold: number | null
}

export interface GridResult {
  axes: { param: string; label: string; type: ParamDef["type"]; values: number[] }[]
  current: Record<string, number>
  rows: GridRow[]
  skipped: { params: Record<string, number>; reason: string }[]
  summary: {
    count: number
    beat_count: number
    beat_ratio: number | null
    vs_buy_hold_median: number | null
    vs_buy_hold_q1: number | null
    vs_buy_hold_q3: number | null
    best: GridBrief | null
  }
  neighbors: (GridBrief & { where: string })[]
  halves: {
    split_date?: string
    first_best: Record<string, number> | null
    first_best_first?: GridHalf
    first_best_second?: GridHalf
    second_rank?: number
    second_count?: number
    note?: string
  }
  yearly: {
    rows: {
      year: number
      days: number
      partial: boolean
      strategy_return: number
      buy_hold_return: number | null
      diff: number | null
    }[]
    beat_years: number
    years: number
  }
  bias_warning: string
  pool_warning: string
  notes?: string[]
}

export interface JournalRow {
  date: string | null
  t: number
  text: string
}

export interface ReplayState {
  session_id: string
  status: "ACTIVE" | "FINISHED"
  blind: boolean
  symbol: string | null
  name: string | null
  market: Market
  currency: string
  lot_size: number
  start: ReplayDay
  today: ReplayDay
  at_end: boolean
  seed: number | null
  compare_strategy_id: string
  run_id: string | null
  account: ReplayAccount
  orders: ReplayOrderRow[]
  fills: ReplayFillRow[]
  blocked: ReplayBlockedRow[]
  journal: JournalRow[]
  /** 只有创建和查询时返回；推进时只返回新增的日线 */
  bars?: ReplayBar[]
}

export interface HorizonStats {
  count: number
  median: number | null
  best: number | null
  worst: number | null
  up_share: number | null
}

export interface LossReference {
  current_drawdown: number
  level: number
  lookback_days: number
  similar_drawdowns: number
  after_120d: HorizonStats
  after_250d: HorizonStats
  episodes: (ReplayDay & {
    drawdown: number
    after_120d: number | null
    after_250d: number | null
  })[]
  data_until: ReplayDay | null
  explanation: string
}

export interface ReplayFinish {
  run_id: string
  rows: CompareRow[]
  skipped: string[]
  metrics: { strategy: Metric[]; buy_hold: Metric[] }
  diagnostics: Diagnostics
  reveal: { symbol: string; name: string; start: string; end: string }
  journal: { date: string; text: string }[]
}

export interface ReplayAdvance {
  bars: ReplayBar[]
  fills: ReplayFillRow[]
  blocked: ReplayBlockedRow[]
  state: ReplayState
  finish?: ReplayFinish
}

export interface ReplaySummary {
  session_id: string
  created_at: string
  status: "ACTIVE" | "FINISHED"
  blind: boolean
  symbol: string | null
  start: string | null
  today: string | null
  run_id: string | null
}

export interface ReplayCreate {
  symbol?: string
  start?: string
  random: boolean
  blind: boolean
  compare_strategy_id?: string
  initial_cash?: string
  seed?: number
}

export interface BarsQuery {
  start?: string
  end?: string
  after?: string
  limit?: number
  adjust?: "none" | "fwd"
}

export const api = {
  stocks: () => get<Stock[]>("/stocks"),
  fees: () => get<Record<Market, MarketFees>>("/fees"),
  checks: (symbol: string) => get<DataCheck[]>(`/stocks/${encodeURIComponent(symbol)}/checks`),
  valuationOn: (symbol: string, date: string) =>
    get<ValuationDay>(
      `/stocks/${encodeURIComponent(symbol)}/valuation?date=${encodeURIComponent(date)}`,
    ),
  startUpdate: (symbols?: string[]) => post<{ job_id: string }>("/data/update", { symbols }),
  updateJob: (id: string) => get<UpdateJob>(`/data/update/${id}`),
  bars: (symbol: string, q: BarsQuery = {}) =>
    get<Bar[]>(`/stocks/${encodeURIComponent(symbol)}/bars`, { ...q }),
  strategies: () => get<StrategySummary[]>("/strategies"),
  strategy: (id: string) => get<StrategyDetail>(`/strategies/${encodeURIComponent(id)}`),
  indicators: () => get<Indicator[]>("/indicators"),
  /** id 为空时新建；“只会买不会卖”时返回 409 NO_EXIT，用户确认后带 confirm 再提交 */
  saveStrategy: (id: string | null, definition: unknown, confirm = false) => {
    const qs = confirm ? "?confirm_no_exit=true" : ""
    return id
      ? post<StrategySummary>(`/strategies/${encodeURIComponent(id)}${qs}`, definition, "PUT")
      : post<StrategySummary>(`/strategies${qs}`, definition)
  },
  deleteStrategy: (id: string) =>
    request<void>(`/strategies/${encodeURIComponent(id)}`, { method: "DELETE" }),
  backtest: (body: BacktestRequest) => post<Run>("/backtests", body),
  run: (id: string) => get<Run>(`/runs/${encodeURIComponent(id)}`),
  runs: (q: { kind?: string; symbol?: string; limit?: number } = {}) =>
    get<RunListItem[]>("/runs", { ...q }),
  exitVariants: () => get<ExitVariant[]>("/compare/exit-variants"),
  compareExits: (body: CompareRequest & { exit_variants?: string[] }) =>
    post<CompareResult>("/compare/exits", body),
  compareTiers: (body: CompareRequest & { tiers?: number[] }) =>
    post<CompareResult>("/compare/tiers", body),
  compareStrategies: (body: {
    symbol: string
    strategy_ids: string[]
    start?: string
    end?: string
  }) => post<CompareResult>("/compare/strategies", body),
  compareStocks: (body: {
    symbols: string[] | "ALL_CN" | "ALL_US"
    strategy_id: string
    start?: string
    end?: string
  }) => post<CompareResult>("/compare/stocks", body),
  startGrid: (body: BacktestRequest & { axes: GridAxisInput[] }) =>
    post<{ job_id: string; total: number }>("/robustness", body),
  gridJob: (id: string) => get<GridJob>(`/robustness/jobs/${id}`),
  gridRun: (id: string) =>
    get<Omit<Run, "result"> & { result: GridResult }>(`/runs/${encodeURIComponent(id)}`),
  replays: () => get<ReplaySummary[]>("/replays"),
  createReplay: (body: ReplayCreate) => post<ReplayState>("/replays", body),
  replay: (id: string) => get<ReplayState>(`/replays/${id}`),
  replayOrder: (id: string, body: ReplayOrderInput) =>
    post<{ order: ReplayOrderRow; state: ReplayState }>(`/replays/${id}/orders`, body),
  replayCancel: (id: string, orderId: string) =>
    del<ReplayState>(`/replays/${id}/orders/${orderId}`),
  replayAdvance: (id: string, mode: "DAY" | "DAYS" | "UNTIL_FILL", n?: number) =>
    post<ReplayAdvance>(`/replays/${id}/advance`, { mode, n }),
  replayJournal: (id: string, text: string) =>
    post<JournalRow[]>(`/replays/${id}/journal`, { text }),
  replayFinish: (id: string) => post<ReplayFinish>(`/replays/${id}/finish`, {}),
}
