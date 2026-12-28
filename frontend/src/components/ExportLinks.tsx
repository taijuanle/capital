import { buttonVariants } from "@/components/ui/button"
import { cn } from "@/lib/utils"

export type ExportTable = "fills" | "equity" | "rows"

const TABLE_TEXT: Record<ExportTable, string> = {
  fills: "成交明细 CSV",
  equity: "逐日资金 CSV",
  rows: "对比表 CSV",
}

/** 下载这条运行记录：HTML 报告离线可看，CSV 用 Excel 能直接打开 */
export function ExportLinks({
  runId,
  report = false,
  tables = [],
  className,
}: {
  runId: string
  report?: boolean
  tables?: ExportTable[]
  className?: string
}) {
  const base = `/api/runs/${encodeURIComponent(runId)}`
  const link = buttonVariants({ variant: "outline", size: "sm" })
  return (
    <div className={cn("flex flex-wrap items-center gap-2", className)}>
      <span className="text-xs text-muted-foreground">导出</span>
      {report && (
        <a className={link} href={`${base}/report`} download>
          HTML 报告
        </a>
      )}
      {tables.map((t) => (
        <a key={t} className={link} href={`${base}/export?table=${t}`} download>
          {TABLE_TEXT[t]}
        </a>
      ))}
    </div>
  )
}
