import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

export interface Column<T> {
  title: string
  cell: (row: T) => ReactNode
  align?: "right"
  className?: string
}

interface Props<T> {
  rows: T[]
  columns: Column<T>[]
  rowKey: (row: T, i: number) => string
  empty: string
}

/** 回测结果里的明细表：表头固定，内容过长时在框内滚动 */
export function DataTable<T>({ rows, columns, rowKey, empty }: Props<T>) {
  if (rows.length === 0) {
    return <p className="py-6 text-sm text-muted-foreground">{empty}</p>
  }
  return (
    <div className="max-h-[440px] overflow-auto">
      <table className="w-full border-collapse text-sm">
        <thead className="sticky top-0 bg-card">
          <tr className="border-b text-left text-muted-foreground">
            {columns.map((c) => (
              <th
                key={c.title}
                className={cn(
                  "py-2 pr-4 font-normal whitespace-nowrap",
                  c.align === "right" && "text-right",
                )}
              >
                {c.title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={rowKey(r, i)} className="border-b border-border/60 last:border-0">
              {columns.map((c) => (
                <td
                  key={c.title}
                  className={cn(
                    "py-2 pr-4",
                    c.align === "right" && "num text-right whitespace-nowrap",
                    c.className,
                  )}
                >
                  {c.cell(r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
