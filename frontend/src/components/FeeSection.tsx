import { Fragment, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { ChevronDown } from "lucide-react"

import { api, type Market, type MarketFees } from "@/api/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { clean, isRate, toFeeInput } from "@/lib/fees"
import { cn } from "@/lib/utils"

function show(k: string, v: string | boolean, unit: string): string {
  if (typeof v === "boolean") return v ? "收取" : "不收"
  return isRate(k) ? `${clean(Number(v) * 100)}%` : `${v} ${unit}`
}

/** 固定费用的现行值；中途改过的写上从哪天起、之前是多少 */
function fixedText(k: string, m: MarketFees, unit: string): string {
  const changes: { from: string; v: string | boolean }[] = []
  for (const s of m.segments) {
    if (!changes.length || changes[changes.length - 1].v !== s[k]) changes.push({ from: s.from, v: s[k] })
  }
  const last = changes[changes.length - 1]
  if (changes.length < 2) return show(k, last.v, unit)
  const prev = changes[changes.length - 2]
  return `${show(k, last.v, unit)}（${last.from} 起；之前 ${show(k, prev.v, unit)}）`
}

/** 回测页的“交易费用”：佣金类和滑点可以改，印花税等由规定决定，只显示 */
export function FeeSection({
  market,
  value,
  onChange,
}: {
  market: Market
  value: Record<string, string>
  onChange: (v: Record<string, string>) => void
}) {
  const fees = useQuery({ queryKey: ["fees"], queryFn: api.fees, staleTime: Infinity })
  const [open, setOpen] = useState(false)
  const m = fees.data?.[market]
  const unit = market === "US" ? "美元" : "元"
  const changed = Object.values(value).filter((v) => v.trim() !== "").length

  return (
    <div className="flex flex-col gap-3">
      <button
        type="button"
        className="flex items-center justify-between text-sm font-medium"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <span>
          交易费用
          <span className="font-normal text-muted-foreground">
            {changed > 0 ? `（已改 ${changed} 项）` : "（默认）"}
          </span>
        </span>
        <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} />
      </button>
      {open &&
        (m ? (
          <div className="flex flex-col gap-3">
            {m.editable.map((k) => (
              <div key={k} className="flex flex-col gap-1.5">
                <Label htmlFor={`fee-${k}`}>
                  {m.labels[k]}
                  <span className="text-muted-foreground">（{isRate(k) ? "%" : unit}）</span>
                </Label>
                <Input
                  id={`fee-${k}`}
                  type="number"
                  inputMode="decimal"
                  min={0}
                  step="any"
                  placeholder={toFeeInput(k, String(m.rates[k]))}
                  value={value[k] ?? ""}
                  onChange={(e) => onChange({ ...value, [k]: e.target.value })}
                />
              </div>
            ))}
            <p className="text-xs text-muted-foreground">
              空着的用默认值（框里的灰字）。改过的费用会写进结果说明，重新打开、重算和下面的对比都沿用。
            </p>
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs text-muted-foreground">
              {m.fixed.map((k) => (
                <Fragment key={k}>
                  <dt>{m.labels[k]}</dt>
                  <dd className="num">{fixedText(k, m, unit)}</dd>
                </Fragment>
              ))}
            </dl>
            <p className="text-xs text-muted-foreground">以上几项由规定决定，不能改。</p>
            {changed > 0 && (
              <Button variant="outline" size="sm" className="self-start" onClick={() => onChange({})}>
                恢复默认费用
              </Button>
            )}
          </div>
        ) : fees.isError ? (
          <p className="text-xs text-destructive">费用设置读取失败：{fees.error.message}</p>
        ) : (
          <p className="text-xs text-muted-foreground">加载中…</p>
        ))}
    </div>
  )
}
