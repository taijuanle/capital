import type { FillRow, FundPlanSummary, TierUseRow } from "@/api/client"
import { DataTable, type Column } from "@/components/trades/DataTable"
import { money, pct } from "@/lib/format"
import { cn } from "@/lib/utils"

interface RoundRow {
  index: number
  uses: TierUseRow[]
  cashLeft: string | null
}

function planText(p: FundPlanSummary) {
  const same = p.tier_weights.every((w) => w === p.tier_weights[0])
  const weights = same
    ? `每档 ${pct(p.tier_weights[0], 1)}`
    : `各档 ${p.tier_weights.map((w) => pct(w, 1)).join("、")}`
  const base = p.base_on === "INITIAL_CASH" ? "初始资金" : "这一轮开始时的总资产"
  const reserve =
    p.reserve_cash_pct > 0 ? `，买入后现金不低于总资产的 ${pct(p.reserve_cash_pct, 0)}` : "，不留现金"
  return `分 ${p.tiers} 档买入，${weights}（按${base}算）${reserve}。`
}

/** 资金计划：每一轮用了几档、每档投了多少、买完后还剩多少现金，以及被计划挡下的次数 */
export function FundPlanPanel({ plan, fills }: { plan: FundPlanSummary; fills: FillRow[] }) {
  const buys = fills.filter((f) => f.side === "BUY")
  const rows: RoundRow[] = plan.rounds.map((uses, i) => {
    const last = uses[uses.length - 1]
    const fill = last && buys.find((f) => f.date === last.date && f.tier === last.tier)
    return { index: i + 1, uses, cashLeft: fill?.cash_after ?? null }
  })
  const tierCols: Column<RoundRow>[] = Array.from({ length: plan.tiers }, (_, k) => ({
    title: `第 ${k + 1} 档`,
    align: "right" as const,
    cell: (r: RoundRow) => {
      const u = r.uses.find((x) => x.tier === k + 1)
      if (!u) return <span className="text-muted-foreground">未用</span>
      return (
        <span className="flex flex-col items-end leading-tight">
          <span>{money(u.amount)}</span>
          <span className="text-xs text-muted-foreground">{u.date}</span>
        </span>
      )
    },
  }))
  const columns: Column<RoundRow>[] = [
    { title: "轮次", cell: (r) => `第 ${r.index} 轮`, className: "whitespace-nowrap" },
    ...tierCols,
    { title: "买完后剩余现金", cell: (r) => money(r.cashLeft), align: "right" },
  ]
  const { FUND_PLAN_EXHAUSTED: exhausted, RESERVE_CASH: reserve } = plan.blocked
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm">{planText(plan)}</p>
      <p className="text-sm text-muted-foreground">
        档位用完后又出现加仓信号{" "}
        <span className={cn("num font-medium", exhausted > 0 ? "text-blocked" : "text-foreground")}>
          {exhausted}
        </span>{" "}
        次；为保留现金少买或没买{" "}
        <span className={cn("num font-medium", reserve > 0 ? "text-blocked" : "text-foreground")}>
          {reserve}
        </span>{" "}
        次。具体日期在“被规则挡住”里。
      </p>
      <DataTable
        rows={rows}
        columns={columns}
        rowKey={(r) => String(r.index)}
        empty="这段时间没有触发过建仓，资金计划没有用到。"
      />
    </div>
  )
}
