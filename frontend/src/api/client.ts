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
}

export interface Bar {
  date: string
  open: string
  high: string
  low: string
  close: string
  volume: number
  trade_status: string
}

export class ApiError extends Error {
  code: string
  status: number
  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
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
    const err = body?.error
    throw new ApiError(res.status, err?.code ?? "HTTP_ERROR", err?.message ?? res.statusText)
  }
  return (await res.json()) as T
}

function get<T>(path: string, params?: Record<string, string | number | undefined>) {
  const query = new URLSearchParams()
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v !== undefined && v !== "") query.set(k, String(v))
  }
  const qs = query.toString()
  return request<T>(`${path}${qs ? `?${qs}` : ""}`)
}

function post<T>(path: string, body: unknown) {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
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
  bars: (symbol: string, q: BarsQuery = {}) =>
    get<Bar[]>(`/stocks/${encodeURIComponent(symbol)}/bars`, { ...q }),
  strategies: () => get<StrategySummary[]>("/strategies"),
  strategy: (id: string) => get<StrategyDetail>(`/strategies/${encodeURIComponent(id)}`),
  backtest: (body: BacktestRequest) => post<Run>("/backtests", body),
  run: (id: string) => get<Run>(`/runs/${encodeURIComponent(id)}`),
  compareExits: (body: CompareRequest & { exit_variants?: string[] }) =>
    post<CompareResult>("/compare/exits", body),
  compareTiers: (body: CompareRequest & { tiers?: number[] }) =>
    post<CompareResult>("/compare/tiers", body),
}
