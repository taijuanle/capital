import type { BlockedRow } from "@/api/client"

import { DataTable, type Column } from "./DataTable"

const columns: Column<BlockedRow>[] = [
  { title: "日期", cell: (b) => b.date, className: "num whitespace-nowrap" },
  {
    title: "原因",
    cell: (b) => <span className="text-blocked">{b.reason_text}</span>,
    className: "whitespace-nowrap",
  },
  { title: "说明", cell: (b) => b.detail, className: "text-muted-foreground" },
]

export function BlockedTable({ blocked }: { blocked: BlockedRow[] }) {
  return (
    <DataTable
      rows={blocked}
      columns={columns}
      rowKey={(b, i) => `${b.order_id}-${b.date}-${i}`}
      empty="没有订单被交易规则挡住。"
    />
  )
}
