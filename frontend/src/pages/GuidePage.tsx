import { useQuery } from "@tanstack/react-query"
import { Link, useSearchParams } from "react-router"

import { api, type ParamDef, type StrategySummary } from "@/api/client"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

const GROUPS = [
  ["TEMPLATE", "我的方法模板"],
  ["BUILTIN", "经典策略"],
  ["USER", "我的规则"],
] as const

const SCOPE: Record<StrategySummary["market_scope"], string> = {
  ALL: "A 股和美股",
  CN: "只用于 A 股",
  US: "只用于美股",
}

function showValue(p: ParamDef, v: number | string | null) {
  if (v === null || v === undefined) return "不限"
  if (typeof v !== "number") return String(v)
  return p.type === "percent" ? `${Math.round(v * 1e6) / 1e4}%` : String(v)
}

function Part({ title, text, children }: { title: string; text?: string; children?: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-sm font-semibold">{title}</h2>
      {text?.trim() ? (
        <p className="text-sm leading-relaxed whitespace-pre-line">{text}</p>
      ) : (
        !children && <p className="text-sm text-muted-foreground">没有填写。</p>
      )}
      {children}
    </section>
  )
}

function Guide({ s }: { s: StrategySummary }) {
  const detail = useQuery({ queryKey: ["strategy", s.id], queryFn: () => api.strategy(s.id) })
  const g = detail.data?.guide
  const params = Object.entries(s.params)
  return (
    <article className="flex max-w-3xl flex-col gap-6">
      <header className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold">{s.name}</h1>
          <Badge variant="secondary">{SCOPE[s.market_scope]}</Badge>
          {s.origin === "USER" && <Badge variant="outline">第 {s.version} 版</Badge>}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" asChild>
            <Link to={`/backtest?strategy=${encodeURIComponent(s.id)}`}>用它回测</Link>
          </Button>
          <Button size="sm" variant="outline" asChild>
            <Link
              to={
                s.origin === "USER"
                  ? `/rules?id=${encodeURIComponent(s.id)}`
                  : `/rules?from=${encodeURIComponent(s.id)}`
              }
            >
              {s.origin === "USER" ? "修改这条规则" : "复制后修改"}
            </Link>
          </Button>
        </div>
      </header>
      {detail.isLoading ? (
        <p className="text-sm text-muted-foreground">加载中…</p>
      ) : (
        <>
          <Part title="规则" text={g?.rule} />
          <Part title="适合什么行情" text={g?.market_fit} />
          <Part title="参数" text={g?.params_text}>
            {params.length > 0 && (
              <table className="w-full text-sm">
                <thead className="text-xs text-muted-foreground">
                  <tr className="border-b">
                    <th className="py-1.5 text-left font-normal">参数</th>
                    <th className="text-right font-normal">默认</th>
                    <th className="text-right font-normal">可调范围</th>
                  </tr>
                </thead>
                <tbody className="num">
                  {params.map(([k, p]) => (
                    <tr key={k} className="border-b last:border-0">
                      <td className="py-1.5 font-sans">{p.label}</td>
                      <td className="text-right">{showValue(p, p.default)}</td>
                      <td className="text-right text-muted-foreground">
                        {p.min === null && p.max === null
                          ? "不限"
                          : `${showValue(p, p.min)} 至 ${showValue(p, p.max)}`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Part>
          <Part title="来源" text={g?.source} />
        </>
      )}
    </article>
  )
}

/** 策略说明：规则、适用行情、参数、来源（US8） */
export function GuidePage() {
  const [search, setSearch] = useSearchParams()
  const strategies = useQuery({ queryKey: ["strategies"], queryFn: api.strategies })
  const all = strategies.data ?? []
  const current = all.find((s) => s.id === search.get("id")) ?? all.find((s) => s.id === "tpl.my_method")

  return (
    <div className="mx-auto grid max-w-[1400px] gap-8 p-6 lg:grid-cols-[260px_minmax(0,1fr)]">
      <nav className="flex flex-col gap-5 lg:sticky lg:top-6 lg:self-start">
        {GROUPS.map(([origin, label]) => {
          const items = all.filter((s) => s.origin === origin)
          if (items.length === 0) return null
          return (
            <div key={origin} className="flex flex-col gap-1">
              <span className="px-2.5 text-xs font-medium text-muted-foreground">{label}</span>
              {items.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setSearch({ id: s.id })}
                  className={cn(
                    "rounded-md px-2.5 py-1.5 text-left text-sm hover:bg-muted",
                    s.id === current?.id && "bg-muted font-medium",
                  )}
                >
                  {s.name}
                </button>
              ))}
            </div>
          )
        })}
      </nav>
      <main className="min-w-0">
        {strategies.isLoading && <p className="text-sm text-muted-foreground">加载中…</p>}
        {current && <Guide key={current.id} s={current} />}
      </main>
    </div>
  )
}
