import type { RoundTripRow } from "@/api/client"
import { money, pct, signedPct, toneOf } from "@/lib/format"
import { cn } from "@/lib/utils"

import { DataTable, type Column } from "./DataTable"

const columns: Column<RoundTripRow>[] = [
  { title: "轮次", cell: (r) => `第 ${r.round_id} 轮`, className: "whitespace-nowrap" },
  {
    title: "持有期间",
    cell: (r) => `${r.start_date} 至 ${r.end_date ?? "回测结束仍持有"}`,
    className: "num whitespace-nowrap",
  },
  { title: "平均成本", cell: (r) => r.avg_cost ?? "—", align: "right" },
  { title: "投入", cell: (r) => money(r.buy_cost), align: "right" },
  { title: "分红", cell: (r) => money(r.dividends), align: "right" },
  {
    title: "盈亏",
    cell: (r) => <span className={toneOf(Number(r.pnl))}>{money(r.pnl)}</span>,
    align: "right",
  },
  {
    title: "收益率",
    cell: (r) => <span className={cn("font-medium", toneOf(r.pnl_pct))}>{signedPct(r.pnl_pct)}</span>,
    align: "right",
  },
  { title: "最大浮亏", cell: (r) => pct(r.max_floating_loss_pct), align: "right" },
  {
    title: "最长套牢",
    cell: (r) => (r.longest_underwater_days ? `${r.longest_underwater_days} 天` : "—"),
    align: "right",
  },
]

export function RoundTripsTable({ rounds }: { rounds: RoundTripRow[] }) {
  return (
    <DataTable
      rows={rounds}
      columns={columns}
      rowKey={(r) => String(r.round_id)}
      empty="还没有形成过一轮完整的买卖。"
    />
  )
}
