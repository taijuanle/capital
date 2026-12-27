import type { Metric } from "@/api/client"

const grouped = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 })
const cents = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })

export function pct(v: number | null | undefined, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—"
  return `${(v * 100).toFixed(digits)}%`
}

export function signedPct(v: number | null | undefined, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—"
  return `${v > 0 ? "+" : ""}${(v * 100).toFixed(digits)}%`
}

export function money(v: string | number | null | undefined) {
  if (v === null || v === undefined || v === "") return "—"
  return cents.format(Number(v))
}

export function metricValue(m: Metric | undefined) {
  if (!m || m.value === null || m.value === undefined) return "—"
  if (typeof m.value === "string") return m.value
  switch (m.unit) {
    case "%":
      return pct(m.value)
    case "":
      return m.value.toFixed(2)
    case "元":
    case "美元":
      return `${money(m.value)} ${m.unit}`
    default:
      return `${grouped.format(m.value)} ${m.unit}`
  }
}

/** 涨跌颜色沿用 A 股习惯：正数红、负数绿 */
export function toneOf(v: number | null | undefined) {
  if (v === null || v === undefined || v === 0 || Number.isNaN(v)) return "text-foreground"
  return v > 0 ? "text-up" : "text-down"
}
