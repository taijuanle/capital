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

async function get<T>(path: string, params?: Record<string, string | number | undefined>) {
  const query = new URLSearchParams()
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v !== undefined && v !== "") query.set(k, String(v))
  }
  const qs = query.toString()
  const res = await fetch(`/api${path}${qs ? `?${qs}` : ""}`)
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    const err = body?.error
    throw new ApiError(res.status, err?.code ?? "HTTP_ERROR", err?.message ?? res.statusText)
  }
  return (await res.json()) as T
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
}
