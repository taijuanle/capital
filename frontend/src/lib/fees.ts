import type { FeeOverrides } from "@/api/client"

/** 按比例收的费用在输入框里用百分数，其余是金额 */
export const isRate = (k: string) =>
  k.endsWith("_rate") || k === "slippage" || k === "stamp_tax_sell"

export function clean(x: number): string {
  return String(Number(x.toPrecision(12)))
}

/** 接口里的小数（0.00025）→ 输入框里的值（0.025，单位 %） */
export function toFeeInput(k: string, v: string): string {
  return isRate(k) ? clean(Number(v) * 100) : v
}

/** 输入框里填了的字段 → 接口要的覆盖值；空着的不发，用默认值 */
export function feeOverrides(inputs: Record<string, string>): FeeOverrides | undefined {
  const out: FeeOverrides = {}
  for (const [k, v] of Object.entries(inputs)) {
    if (v.trim() !== "") out[k] = isRate(k) ? clean(Number(v) / 100) : v.trim()
  }
  return Object.keys(out).length ? out : undefined
}
