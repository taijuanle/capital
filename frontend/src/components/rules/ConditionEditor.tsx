import { useQuery } from "@tanstack/react-query"
import { Plus, X } from "lucide-react"

import { api, type Indicator } from "@/api/client"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { type Cond, type Group, type IndicatorRef, OPS, isIndicatorRef } from "@/lib/rule"

import { useRule } from "./RuleContext"
import { ValueInput } from "./ValueInput"

function useIndicator(name: string): Indicator | undefined {
  return useRule().indicators.find((i) => i.name === name)
}

/** 指标和它的参数，例如“简单均线 天数 20” */
export function IndicatorPicker({
  value,
  onChange,
}: {
  value: IndicatorRef
  onChange: (v: IndicatorRef) => void
}) {
  const { indicators, market } = useRule()
  const spec = useIndicator(value.indicator)
  const stocks = useQuery({ queryKey: ["stocks"], queryFn: api.stocks })
  const missing =
    spec?.needs_valuation === "pe"
      ? (stocks.data ?? []).filter(
          (s) =>
            s.role !== "BENCHMARK" && !s.has_valuation && (market === "ALL" || s.market === market),
        )
      : []
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Select value={value.indicator} onValueChange={(v) => onChange({ indicator: v, params: {} })}>
        <SelectTrigger className="min-w-36" title={spec?.explanation}>
          <SelectValue placeholder="选择指标" />
        </SelectTrigger>
        <SelectContent>
          {indicators.map((i) => (
            <SelectItem
              key={i.name}
              value={i.name}
              disabled={i.needs_valuation === "pb" && market === "US"}
            >
              {i.label}
              {i.needs_valuation && (
                <span className="text-muted-foreground">
                  {i.needs_valuation === "pb" ? "（仅 A 股）" : "（需要估值数据）"}
                </span>
              )}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {spec?.params.map((p) => {
        const v = value.params[p.name]
        const set = (nv: unknown) => {
          const params = { ...value.params }
          if (nv === null || nv === undefined) delete params[p.name]
          else params[p.name] = nv as number | string
          onChange({ ...value, params })
        }
        return (
          <span key={p.name} className="flex items-center gap-1 text-xs text-muted-foreground">
            {p.label}
            {p.type === "choice" ? (
              <Select value={String(v ?? p.default)} onValueChange={set}>
                <SelectTrigger className="text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {p.choices.map((c) => (
                    <SelectItem key={c} value={c}>
                      {CHOICE_LABEL[c] ?? c}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            ) : (
              <ValueInput
                value={v ?? null}
                onChange={set}
                percent={p.type === "percent"}
                className="w-16"
                placeholder={String(p.default)}
              />
            )}
          </span>
        )
      })}
      {missing.length > 0 && (
        <p className="basis-full text-xs text-muted-foreground">
          这些股票没有市盈率，用不了这个条件：
          {missing
            .map((s) => `${s.name}（${s.valuation_note ?? "本地还没有估值数据，请先更新"}）`)
            .join("；")}
        </p>
      )}
    </div>
  )
}

const CHOICE_LABEL: Record<string, string> = {
  open: "开盘价",
  high: "最高价",
  low: "最低价",
  close: "收盘价",
  dif: "快线 DIF",
  dea: "慢线 DEA",
  hist: "柱",
  upper: "上轨",
  middle: "中轨",
  lower: "下轨",
}

function ConditionRow({
  cond,
  onChange,
  onRemove,
}: {
  cond: Cond
  onChange: (c: Cond) => void
  onRemove: () => void
}) {
  const { indicators } = useRule()
  const spec = useIndicator(cond.indicator)
  const byIndicator = isIndicatorRef(cond.value)
  const percent = spec?.unit === "%"
  return (
    <div className="rounded-md border bg-muted/30 px-3 py-2">
      <div className="flex flex-wrap items-center gap-2">
        <IndicatorPicker
          value={cond}
          onChange={(r) => {
            const state = indicators.find((i) => i.name === r.indicator)?.kind === "state"
            const op = state && cond.op.startsWith("cross") ? ">=" : cond.op
            onChange({ ...cond, ...r, op })
          }}
        />
        <Select value={cond.op} onValueChange={(op) => onChange({ ...cond, op: op as Cond["op"] })}>
          <SelectTrigger className="w-20">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {OPS.map((o) => (
              <SelectItem key={o.value} value={o.value} disabled={o.cross && spec?.kind === "state"}>
                {o.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select
          value={byIndicator ? "indicator" : "number"}
          onValueChange={(m) =>
            onChange({
              ...cond,
              value: m === "indicator" ? { indicator: "sma", params: {} } : 0,
            })
          }
        >
          <SelectTrigger className="text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="number">数值</SelectItem>
            <SelectItem value="indicator">另一个指标</SelectItem>
          </SelectContent>
        </Select>
        {isIndicatorRef(cond.value) ? (
          <IndicatorPicker value={cond.value} onChange={(v) => onChange({ ...cond, value: v })} />
        ) : (
          <ValueInput
            value={cond.value}
            onChange={(v) => onChange({ ...cond, value: v ?? 0 })}
            percent={percent}
          />
        )}
        <Button
          variant="ghost"
          size="icon"
          className="ml-auto size-7"
          onClick={onRemove}
          aria-label="删除条件"
        >
          <X className="size-4" />
        </Button>
      </div>
      {spec && <p className="mt-1.5 text-xs text-muted-foreground">{spec.explanation}</p>}
    </div>
  )
}

export function ConditionList({
  items,
  onChange,
  blank,
  empty,
}: {
  items: Cond[]
  onChange: (items: Cond[]) => void
  blank: Cond
  empty?: string
}) {
  return (
    <div className="flex flex-col gap-2">
      {items.length === 0 && empty && <p className="text-sm text-muted-foreground">{empty}</p>}
      {items.map((c, i) => (
        <ConditionRow
          key={i}
          cond={c}
          onChange={(nc) => onChange(items.map((x, j) => (j === i ? nc : x)))}
          onRemove={() => onChange(items.filter((_, j) => j !== i))}
        />
      ))}
      <Button
        variant="outline"
        size="sm"
        className="self-start"
        onClick={() => onChange([...items, structuredClone(blank)])}
      >
        <Plus className="size-4" />
        添加条件
      </Button>
    </div>
  )
}

/** all 全部满足，并且 any 为空或满足其中任一 */
export function GroupEditor({
  group,
  onChange,
  blank,
  empty,
}: {
  group: Group
  onChange: (g: Group) => void
  blank: Cond
  empty?: string
}) {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-1.5">
        <span className="text-xs font-medium text-muted-foreground">以下条件全部满足</span>
        <ConditionList
          items={group.all}
          onChange={(all) => onChange({ ...group, all })}
          blank={blank}
          empty={empty}
        />
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-xs font-medium text-muted-foreground">
          并且满足以下任一（不填表示不需要）
        </span>
        <ConditionList items={group.any} onChange={(any) => onChange({ ...group, any })} blank={blank} />
      </div>
    </div>
  )
}
