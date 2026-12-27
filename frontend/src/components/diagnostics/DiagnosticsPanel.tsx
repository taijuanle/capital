import type { DiagnosticItem, Diagnostics, RiseWindow, SellDiagnosticRow } from "@/api/client"
import { DataTable, type Column } from "@/components/trades/DataTable"
import { money, pct, signedPct, toneOf } from "@/lib/format"
import { cn } from "@/lib/utils"

/** 汇总里的顺序：先问题一（卖早），再问题二（割肉、扛多久），最后问题三（没钱补） */
const GROUPS: { title: string; keys: string[] }[] = [
  { title: "是不是卖早了", keys: ["sell_count", "sold_early", "avg_rise_250", "hold_to_end_diff"] },
  {
    title: "是不是割在了底部、要扛多久",
    keys: ["loss_sells", "loss_rebound", "loss_never_back", "max_floating_loss", "longest_underwater"],
  },
  { title: "有没有钱补仓、分批有没有买得更便宜", keys: ["no_money", "avg_cost_vs_mean"] },
]

function itemValue(it: DiagnosticItem) {
  const v = it.value
  if (v === null || v === undefined) return "—"
  if (it.unit === "%") return signedPct(v as number)
  if (it.unit === "元" || it.unit === "美元") return `${money(v)} ${it.unit}`
  return `${v} ${it.unit}`
}

function Dates({ dates }: { dates?: string[] }) {
  if (!dates || dates.length === 0) return null
  const shown = dates.slice(0, 6)
  return (
    <div className="num flex flex-wrap gap-1 text-xs text-muted-foreground">
      {shown.map((d) => (
        <span key={d} className="rounded bg-muted px-1.5 py-0.5">
          {d}
        </span>
      ))}
      {dates.length > shown.length && <span className="py-0.5">等 {dates.length} 个</span>}
    </div>
  )
}

function rise(w: RiseWindow) {
  if (w.value === null) return "—"
  return (
    <span className={toneOf(w.value)} title={w.partial ? `区间只剩 ${w.days} 个交易日` : undefined}>
      {signedPct(w.value)}
      {w.partial && <sup className="text-muted-foreground">*</sup>}
    </span>
  )
}

function daysBack(n: number | null, loss: boolean) {
  if (!loss) return ""
  return n === null ? <span className="text-muted-foreground">区间内未回到</span> : `${n} 天`
}

const columns: Column<SellDiagnosticRow>[] = [
  { title: "卖出日", cell: (r) => r.date, className: "num whitespace-nowrap" },
  { title: "卖出价", cell: (r) => r.price, align: "right" },
  { title: "股数", cell: (r) => r.quantity, align: "right" },
  {
    title: "原因",
    cell: (r) => (
      <span className="flex items-center gap-1.5 whitespace-nowrap">
        {r.is_loss && <span className="rounded bg-down/10 px-1 text-xs text-down">亏损</span>}
        {r.reason || "—"}
      </span>
    ),
  },
  { title: "60 天内最多再涨", cell: (r) => rise(r.max_rise["60"]), align: "right" },
  { title: "120 天", cell: (r) => rise(r.max_rise["120"]), align: "right" },
  { title: "250 天", cell: (r) => rise(r.max_rise["250"]), align: "right" },
  {
    title: "拿到结束的差额",
    cell: (r) => <span className={toneOf(Number(r.hold_to_end_diff))}>{money(r.hold_to_end_diff)}</span>,
    align: "right",
  },
  {
    title: "割肉后最大反弹",
    cell: (r) => (r.is_loss ? pct(r.max_rebound) : ""),
    align: "right",
  },
  { title: "回到卖出价", cell: (r) => daysBack(r.days_to_sell_price, r.is_loss), align: "right" },
  { title: "回到成本", cell: (r) => daysBack(r.days_to_cost, r.is_loss), align: "right" },
]

/** 交易习惯诊断：对应三个老问题的汇总，以及每笔卖出后的走势 */
export function DiagnosticsPanel({ diagnostics }: { diagnostics: Diagnostics }) {
  const s = diagnostics.summary ?? {}
  if (Object.keys(s).length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        这次运行没有诊断数据（较早版本生成的记录），重新运行一次即可看到。
      </p>
    )
  }
  return (
    <div className="flex flex-col gap-6">
      {GROUPS.map((g) => (
        <section key={g.title} className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">{g.title}</h3>
          <div className="grid gap-x-8 gap-y-4 sm:grid-cols-2 xl:grid-cols-3">
            {g.keys
              .filter((k) => s[k])
              .map((k) => {
                const it = s[k]
                const flagged =
                  ["sold_early", "loss_sells", "no_money"].includes(k) && Number(it.value) > 0
                return (
                  <div key={k} className="flex flex-col gap-1">
                    <span className="text-xs text-muted-foreground">{it.label}</span>
                    <span className={cn("num text-xl font-medium", flagged && "text-blocked")}>
                      {itemValue(it)}
                    </span>
                    <p className="text-xs leading-relaxed text-muted-foreground">{it.explanation}</p>
                    <Dates dates={it.dates} />
                  </div>
                )
              })}
          </div>
        </section>
      ))}
      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">每笔卖出之后</h3>
        <p className="text-xs text-muted-foreground">
          “最多再涨”是卖出后 N 个交易日里最高收盘价比卖出价高多少，按复权价算；带 * 的表示区间剩余天数不够 N 天，按实际天数算。
          亏损卖出才看反弹和回本天数。
        </p>
        <DataTable
          rows={diagnostics.sells}
          columns={columns}
          rowKey={(r) => r.fill_id}
          empty="这段时间没有卖出。"
        />
      </section>
    </div>
  )
}
