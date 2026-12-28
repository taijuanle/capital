import { Link } from "react-router"

import type { CompareResult, CompareRow } from "@/api/client"
import { ExportLinks } from "@/components/ExportLinks"
import { DataTable, type Column } from "@/components/trades/DataTable"
import { pct, signedPct, toneOf } from "@/lib/format"
import { cn } from "@/lib/utils"

function metric(r: CompareRow, key: string) {
  const v = r.metrics.find((m) => m.key === key)?.value
  return typeof v === "number" ? v : null
}

function best(rows: CompareRow[], key: string, higher = true) {
  const vals = rows.map((r) => metric(r, key)).filter((v): v is number => v !== null)
  if (vals.length < 2) return null
  return higher ? Math.max(...vals) : Math.min(...vals)
}

/** 对比结果：每行一次完整回测，点名称打开那次回测的详情 */
export function CompareTable({ data }: { data: CompareResult }) {
  const topReturn = best(data.rows, "total_return")
  const smallestDd = best(data.rows, "max_drawdown")
  const columns: Column<CompareRow>[] = [
    {
      title: "做法",
      cell: (r) => (
        <Link to={`/backtest?run=${r.run_id}`} className="underline-offset-4 hover:underline">
          {r.label}
        </Link>
      ),
    },
    {
      title: "总收益",
      cell: (r) => {
        const v = metric(r, "total_return")
        return (
          <span className={cn(toneOf(v), v === topReturn && "font-semibold")}>{signedPct(v)}</span>
        )
      },
      align: "right",
    },
    {
      title: "比买入持有",
      cell: (r) => <span className={toneOf(r.vs_buy_hold)}>{signedPct(r.vs_buy_hold)}</span>,
      align: "right",
    },
    {
      title: "最大回撤",
      cell: (r) => {
        const v = metric(r, "max_drawdown")
        return <span className={cn(v === smallestDd && "font-semibold")}>{pct(v)}</span>
      },
      align: "right",
    },
    { title: "买入笔数", cell: (r) => r.buy_count, align: "right" },
    { title: "卖出笔数", cell: (r) => r.sell_count, align: "right" },
    { title: "平均买入价", cell: (r) => r.avg_buy_price ?? "—", align: "right" },
    { title: "卖飞次数", cell: (r) => r.diagnostics.sold_early ?? "—", align: "right" },
    { title: "资金不足次数", cell: (r) => r.diagnostics.no_money ?? "—", align: "right" },
  ]
  return (
    <div className="flex flex-col gap-3">
      {data.note && <p className="text-sm text-muted-foreground">{data.note}</p>}
      <DataTable
        rows={data.rows}
        columns={columns}
        rowKey={(r) => r.run_id}
        empty="没有可对比的结果。"
      />
      {(data.skipped ?? []).length > 0 && (
        <ul className="text-xs text-muted-foreground">
          {data.skipped!.map((s) => (
            <li key={s}>未参与对比：{s}</li>
          ))}
        </ul>
      )}
      <p className="border-l-2 border-blocked/60 pl-3 text-xs leading-relaxed text-muted-foreground">
        {data.bias_warning}
      </p>
      <ExportLinks runId={data.parent_run_id} tables={["rows"]} />
    </div>
  )
}
