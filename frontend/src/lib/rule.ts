/**
 * 规则表单里的策略定义（contracts/strategy-definition.md）。
 * 原文里条件组可以简写成一个条件或一个列表，这里统一成 {all, any}，保存时原样提交给后端校验。
 */

/** 数值，或者 "${参数名}" 引用 params 里的可调参数 */
export type Num = number | string

export type Op = ">" | ">=" | "<" | "<=" | "cross_above" | "cross_below"

export interface IndicatorRef {
  indicator: string
  params: Record<string, Num>
}

export interface Cond extends IndicatorRef {
  op: Op
  value: Num | IndicatorRef
}

export interface Group {
  all: Cond[]
  any: Cond[]
}

export interface RuleParam {
  label: string
  type: "int" | "float" | "percent" | "choice"
  default: Num
  min: number | null
  max: number | null
  choices?: string[] | null
}

export type AddKind = "step" | "indicator_step" | "conditions" | "schedule"

export interface AddRule {
  rule: AddKind
  step: Num | null
  indicator: IndicatorRef | null
  conditions: Group
  any_extra: Cond[]
  every: "MONTH" | "WEEK"
}

export type SellKind = "POSITION_PERCENT" | "SHARES"
export type SizingKind = "FUND_PLAN_TIER" | "AMOUNT" | "TARGET_PERCENT" | "SHARES" | "INITIAL_PERCENT"

export interface Rule {
  name: string
  market_scope: "ALL" | "CN" | "US"
  params: Record<string, RuleParam>
  environment: Cond[]
  entry: Group
  add: AddRule | null
  exit: { when: Group; sell: { kind: SellKind; value: Num } }[]
  trailing_take_profit: { activate_profit: Num; drawdown_from_peak: Num } | null
  stop_loss: { value: Num } | null
  keep_base_position: Num
  reentry: boolean
  order: { type: "MARKET_OPEN" | "LIMIT"; limit_offset: Num; valid_days: Num }
  sizing: { kind: SizingKind; value: Num | null }
  fund_plan: {
    tiers: number
    tier_weights: Num[]
    reserve_cash_pct: Num
    base_on: "EQUITY_AT_ROUND_START" | "INITIAL_CASH"
  } | null
  guide: { rule: string; market_fit: string; params_text: string; source: string }
}

export const OPS: { value: Op; label: string; cross?: boolean }[] = [
  { value: ">=", label: "≥" },
  { value: ">", label: ">" },
  { value: "<=", label: "≤" },
  { value: "<", label: "<" },
  { value: "cross_above", label: "上穿", cross: true },
  { value: "cross_below", label: "下穿", cross: true },
]

const REF = /^\$\{(\w+)\}$/

export function paramOf(v: unknown): string | null {
  return typeof v === "string" ? (REF.exec(v)?.[1] ?? null) : null
}

export function refTo(name: string): string {
  return `\${${name}}`
}

export function isIndicatorRef(v: unknown): v is IndicatorRef {
  return typeof v === "object" && v !== null && "indicator" in v
}

type Raw = Record<string, unknown>

function cond(c: Raw): Cond {
  const value = c.value as Num | Raw
  return {
    indicator: String(c.indicator),
    params: { ...((c.params as Record<string, Num>) ?? {}) },
    op: c.op as Op,
    value: isIndicatorRef(value)
      ? { indicator: String(value.indicator), params: { ...((value.params as Record<string, Num>) ?? {}) } }
      : (value as Num),
  }
}

function group(g: unknown): Group {
  if (!g) return { all: [], any: [] }
  if (Array.isArray(g)) return { all: g.map(cond), any: [] }
  const o = g as Raw
  if ("indicator" in o) return { all: [cond(o)], any: [] }
  return {
    all: ((o.all as Raw[]) ?? []).map(cond),
    any: ((o.any as Raw[]) ?? []).map(cond),
  }
}

export function blankGroup(): Group {
  return { all: [], any: [] }
}

export function blankAdd(rule: AddKind = "step"): AddRule {
  return { rule, step: 0.1, indicator: null, conditions: blankGroup(), any_extra: [], every: "MONTH" }
}

export function fromDefinition(raw: Raw): Rule {
  const add = raw.add as Raw | null | undefined
  const fp = raw.fund_plan as Raw | null | undefined
  const order = (raw.order as Raw) ?? {}
  const sizing = raw.sizing as Raw
  const guide = (raw.guide as Raw) ?? {}
  const params: Record<string, RuleParam> = {}
  for (const [k, p] of Object.entries((raw.params as Record<string, Raw>) ?? {})) {
    params[k] = {
      label: String(p.label ?? k),
      type: (p.type as RuleParam["type"]) ?? "float",
      default: p.default as Num,
      min: (p.min as number | null) ?? null,
      max: (p.max as number | null) ?? null,
      choices: (p.choices as string[] | null) ?? null,
    }
  }
  return {
    name: String(raw.name ?? ""),
    market_scope: (raw.market_scope as Rule["market_scope"]) ?? "ALL",
    params,
    environment: ((raw.environment as Raw[]) ?? []).map(cond),
    entry: group(raw.entry),
    add: add
      ? {
          rule: add.rule as AddKind,
          step: (add.step as Num) ?? null,
          indicator: isIndicatorRef(add.indicator)
            ? {
                indicator: String(add.indicator.indicator),
                params: { ...(add.indicator.params ?? {}) },
              }
            : null,
          conditions: group(add.conditions),
          any_extra: ((add.any_extra as Raw[]) ?? []).map(cond),
          every: (add.every as AddRule["every"]) ?? "MONTH",
        }
      : null,
    exit: ((raw.exit as Raw[]) ?? []).map((s) => ({
      when: group(s.when),
      sell: { ...(s.sell as Rule["exit"][number]["sell"]) },
    })),
    trailing_take_profit: raw.trailing_take_profit
      ? { ...(raw.trailing_take_profit as NonNullable<Rule["trailing_take_profit"]>) }
      : null,
    stop_loss: raw.stop_loss ? { value: (raw.stop_loss as Raw).value as Num } : null,
    keep_base_position: (raw.keep_base_position as Num) ?? 0,
    reentry: (raw.reentry as boolean) ?? true,
    order: {
      type: (order.type as Rule["order"]["type"]) ?? "MARKET_OPEN",
      limit_offset: (order.limit_offset as Num) ?? 0,
      valid_days: (order.valid_days as Num) ?? 1,
    },
    sizing: { kind: sizing.kind as SizingKind, value: (sizing.value as Num) ?? null },
    fund_plan: fp
      ? {
          tiers: Number(fp.tiers),
          tier_weights: [...(fp.tier_weights as Num[])],
          reserve_cash_pct: (fp.reserve_cash_pct as Num) ?? 0,
          base_on: (fp.base_on as NonNullable<Rule["fund_plan"]>["base_on"]) ?? "EQUITY_AT_ROUND_START",
        }
      : null,
    guide: {
      rule: String(guide.rule ?? ""),
      market_fit: String(guide.market_fit ?? ""),
      params_text: String(guide.params_text ?? ""),
      source: String(guide.source ?? ""),
    },
  }
}

/** 只提交和这一种加仓规则有关的字段，其余字段后端会当成多余字段拒绝或误用 */
function addOut(a: AddRule) {
  const out: Raw = { rule: a.rule }
  if (a.rule === "step" || a.rule === "indicator_step") out.step = a.step
  if (a.rule === "indicator_step") out.indicator = a.indicator
  if (a.rule === "conditions") out.conditions = a.conditions
  if (a.rule === "schedule") out.every = a.every
  if (a.any_extra.length) out.any_extra = a.any_extra
  return out
}

export function toDefinition(r: Rule): Raw {
  return {
    name: r.name,
    market_scope: r.market_scope,
    params: r.params,
    environment: r.environment,
    entry: r.entry,
    add: r.add ? addOut(r.add) : null,
    exit: r.exit,
    trailing_take_profit: r.trailing_take_profit,
    stop_loss: r.stop_loss ? { kind: "LOSS_PCT", value: r.stop_loss.value } : null,
    keep_base_position: r.keep_base_position,
    reentry: r.reentry,
    order: r.order,
    sizing: r.sizing.kind === "FUND_PLAN_TIER" ? { kind: r.sizing.kind } : r.sizing,
    fund_plan: r.fund_plan,
    guide: r.guide,
  }
}

/** 空白规则：近 3 年高点回撤 30% 建仓，盈利 30% 全部卖出，一次买满 */
export function blankRule(): Rule {
  return fromDefinition({
    name: "",
    market_scope: "ALL",
    entry: {
      all: [{ indicator: "drawdown_from_high", params: { years: 3 }, op: ">=", value: 0.3 }],
    },
    exit: [
      {
        when: { indicator: "profit_pct", op: ">=", value: 0.3 },
        sell: { kind: "POSITION_PERCENT", value: 1 },
      },
    ],
    sizing: { kind: "TARGET_PERCENT", value: 1 },
  })
}
