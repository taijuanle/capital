import type { FillRow } from "@/api/client"
import { money } from "@/lib/format"
import { cn } from "@/lib/utils"

import { DataTable, type Column } from "./DataTable"

const columns: Column<FillRow>[] = [
  { title: "日期", cell: (f) => f.date, className: "num whitespace-nowrap" },
  {
    title: "方向",
    cell: (f) => (
      <span className={cn("font-medium", f.side === "BUY" ? "text-up" : "text-down")}>
        {f.side === "BUY" ? "买入" : "卖出"}
      </span>
    ),
  },
  { title: "成交价", cell: (f) => f.price, align: "right" },
  { title: "数量", cell: (f) => f.quantity.toLocaleString("zh-CN"), align: "right" },
  { title: "成交额", cell: (f) => money(f.amount), align: "right" },
  { title: "费用", cell: (f) => money(f.fees.total), align: "right" },
  { title: "成交后现金", cell: (f) => money(f.cash_after), align: "right" },
  {
    title: "原因",
    cell: (f) => f.reason ?? "",
    className: "text-muted-foreground",
  },
]

export function FillsTable({ fills }: { fills: FillRow[] }) {
  return (
    <DataTable
      rows={fills}
      columns={columns}
      rowKey={(f) => f.fill_id}
      empty="这段时间里策略没有成交过。"
    />
  )
}
