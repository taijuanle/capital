import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useCallback, useEffect, useState } from "react"

import { api, type DataCheck, type Stock } from "@/api/client"
import { DataTable, type Column } from "@/components/trades/DataTable"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { pct, signedPct } from "@/lib/format"
import { cn } from "@/lib/utils"

const MARKET = { CN: "A 股", US: "美股" } as const

const SOURCE_TEXT: Record<string, string> = {
  baostock: "baostock",
  "yfinance+split_restore": "yfinance（已还原拆股）",
  akshare_sina: "新浪",
  akshare_tx: "腾讯",
  akshare_sina_us: "新浪",
}

const CHECK_TEXT: Record<DataCheck["check"], string> = {
  MISSING_DAY: "缺失交易日",
  OHLC_ORDER: "价格大小关系",
  ABNORMAL_JUMP: "异常跳变",
  SOURCE_DIFF: "两个来源不一致",
  DUPLICATE: "重复日期",
  VALUATION_DIFF: "市盈率与核对源不一致",
}

const SEVERITY_TEXT: Record<DataCheck["severity"], string> = {
  ERROR: "错误",
  WARN: "需核对",
  INFO: "提示",
}

function sourceText(s: string | null) {
  return s ? (SOURCE_TEXT[s] ?? s) : "—"
}

function StatusBadge({ stock }: { stock: Stock }) {
  if (stock.status === "UNAVAILABLE") {
    return <Badge variant="destructive">{stock.last_date ? "有错误，不可用" : "没有数据"}</Badge>
  }
  if (stock.status === "CHECK") return <Badge variant="outline">需核对 {stock.issues} 处</Badge>
  if (!stock.checked_at) return <Badge variant="secondary">未检查</Badge>
  return <Badge variant="secondary">正常</Badge>
}

/** 市盈率从哪天开始有；美股另写最近一份财报；没有时写原因 */
function ValuationCell({ stock: s }: { stock: Stock }) {
  if (s.role === "BENCHMARK") return <span className="text-muted-foreground">—</span>
  if (s.has_valuation) {
    return (
      <span className="text-xs">
        <span className="num">{s.valuation_from}</span> 起
        {s.valuation_latest_filed && (
          <span className="block text-muted-foreground">
            最近财报 <span className="num">{s.valuation_latest_filed}</span>
          </span>
        )}
      </span>
    )
  }
  return (
    <span className="text-xs text-muted-foreground" title={s.valuation_note ?? undefined}>
      {s.valuation_note ? `没有：${s.valuation_note}` : s.last_date ? "还没有，点更新下载财报" : "—"}
    </span>
  )
}

function detailText(c: DataCheck): string {
  const d = c.detail as Record<string, string | number | undefined>
  const span = d.days && Number(d.days) > 1 ? `共 ${d.days} 天，到 ${d.to}；` : ""
  switch (c.check) {
    case "MISSING_DAY":
      return `缺 ${d.days} 天，到 ${d.to}`
    case "ABNORMAL_JUMP":
      return `涨跌 ${signedPct(Number(d.change), 1)}，当天上限 ${pct(Number(d.limit), 1)}`
    case "SOURCE_DIFF":
      return (
        `${span}最大差 ${pct(Number(d.max_diff), 2)}（${d.at}：本地 ${d.close}，` +
        `${sourceText(String(d.source))} ${d.close_verify}）`
      )
    case "OHLC_ORDER":
      return d.note ? String(d.note) : `开 ${d.open} 高 ${d.high} 低 ${d.low} 收 ${d.close}`
    case "VALUATION_DIFF":
      return (
        (d.note ? `${d.note}；` : `相差 ${pct(Number(d.diff), 1)}；`) +
        `本地 ${d.pe ?? "—"}（四季每股收益 ${d.eps ?? "—"}，财报 ${d.eps_filed ?? "—"}），` +
        `${sourceText(String(d.source))} ${d.pe_verify ?? "—"}（${d.eps_verify ?? "—"}）`
      )
    default:
      return d.note ? String(d.note) : ""
  }
}

function needsLook(c: DataCheck) {
  return c.severity === "ERROR" || (c.severity === "WARN" && !c.explanation)
}

const CHECK_COLUMNS: Column<DataCheck>[] = [
  { title: "日期", cell: (c) => <span className="num whitespace-nowrap">{c.date}</span> },
  { title: "检查项", cell: (c) => <span className="whitespace-nowrap">{CHECK_TEXT[c.check]}</span> },
  {
    title: "级别",
    cell: (c) => (
      <span
        className={cn(
          "whitespace-nowrap",
          needsLook(c) && "font-medium text-destructive",
          !needsLook(c) && "text-muted-foreground",
        )}
      >
        {c.severity === "WARN" && c.explanation ? "已解释" : SEVERITY_TEXT[c.severity]}
      </span>
    ),
  },
  { title: "情况", cell: detailText, className: "min-w-[280px]" },
  {
    title: "解释",
    cell: (c) => c.explanation ?? <span className="text-muted-foreground">待核对</span>,
    className: "min-w-[280px] text-muted-foreground",
  },
]

/** 查某一天的市盈率，美股能看到用的是哪一份财报 */
function ValuationLookup({ stock }: { stock: Stock }) {
  const [day, setDay] = useState(stock.last_date ?? "")
  const [asked, setAsked] = useState<string | null>(null)
  const q = useQuery({
    queryKey: ["valuation-on", stock.symbol, asked],
    queryFn: () => api.valuationOn(stock.symbol, asked as string),
    enabled: !!asked,
  })
  const v = q.data
  const unit = stock.market === "US" ? "美元" : "元"
  return (
    <div className="mb-4 flex flex-col gap-1.5 border-b pb-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted-foreground">查某天的市盈率</span>
        <Input
          type="date"
          className="h-8 w-40"
          value={day}
          min={stock.valuation_from ?? undefined}
          max={stock.last_date ?? undefined}
          onChange={(e) => setDay(e.target.value)}
        />
        <Button size="sm" variant="outline" disabled={!day} onClick={() => setAsked(day)}>
          查询
        </Button>
      </div>
      {q.isError && <p className="text-destructive">{(q.error as Error).message}</p>}
      {v && (
        <>
          <p>
            <span className="num">{v.date}</span> 市盈率{" "}
            <span className="num font-medium">{v.pe_ttm ?? "—"}</span>
            {v.pb_mrq !== null && (
              <>
                ，市净率 <span className="num">{v.pb_mrq}</span>
              </>
            )}
            {v.eps_ttm !== null && (
              <>
                ；四个季度摊薄每股收益合计 <span className="num">{v.eps_ttm}</span> {unit}，截至{" "}
                <span className="num">{v.eps_period_end}</span> 这一季，所用财报中最晚的一份{" "}
                <span className="num">{v.eps_filed}</span> 公告
              </>
            )}
            。
          </p>
          {v.note && <p className="text-muted-foreground">{v.note}</p>}
          <p className="text-xs text-muted-foreground">算法：{v.method}</p>
        </>
      )}
    </div>
  )
}

function ChecksPanel({ stock }: { stock: Stock }) {
  const checks = useQuery({
    queryKey: ["checks", stock.symbol],
    queryFn: () => api.checks(stock.symbol),
  })
  const [onlyOpen, setOnlyOpen] = useState(false)
  const rows = (checks.data ?? []).filter((c) => !onlyOpen || needsLook(c))
  const verify = stock.verify_source ? `，校验源${sourceText(stock.verify_source)}` : ""

  return (
    <section className="rounded-lg border bg-card p-4">
      <div className="mb-3 flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h2 className="text-sm font-medium">
          {stock.name}（{stock.symbol}）检查明细
        </h2>
        <span className="text-xs text-muted-foreground">
          {stock.checked_at ? `检查于 ${stock.checked_at.replace("T", " ")}${verify}` : "还没有检查过"}
        </span>
        {stock.verify_note && <span className="text-xs text-destructive">{stock.verify_note}</span>}
        <div className="ml-auto flex items-center gap-2">
          <Checkbox id="only-open" checked={onlyOpen} onCheckedChange={(v) => setOnlyOpen(v === true)} />
          <Label htmlFor="only-open" className="text-xs font-normal">
            只看需核对的
          </Label>
        </div>
      </div>
      {stock.has_valuation && <ValuationLookup stock={stock} />}
      {checks.isError ? (
        <p className="text-sm text-destructive">读取检查结果失败：{String(checks.error)}</p>
      ) : (
        <DataTable
          rows={rows}
          columns={CHECK_COLUMNS}
          rowKey={(c, i) => `${c.check}-${c.date}-${i}`}
          empty={
            checks.isLoading
              ? "加载中…"
              : onlyOpen || stock.checked_at
                ? "没有需要核对的问题"
                : "还没有检查过，点“更新”会在下载后检查"
          }
        />
      )}
    </section>
  )
}

function UpdateProgress({ jobId, onDone }: { jobId: string; onDone: () => void }) {
  const job = useQuery({
    queryKey: ["update-job", jobId],
    queryFn: () => api.updateJob(jobId),
    refetchInterval: (q) => (q.state.data?.status === "DONE" ? false : 1000),
  })
  const done = job.data?.status === "DONE"
  useEffect(() => {
    if (done) onDone()
  }, [done, onDone])

  if (job.isError) return <p className="text-sm text-destructive">读取进度失败：{String(job.error)}</p>
  const d = job.data
  const ratio = d && d.total ? d.done / d.total : 0
  return (
    <section className="rounded-lg border bg-card p-4">
      <div className="mb-2 flex items-baseline gap-3 text-sm">
        <span className="font-medium">{done ? "更新完成" : "正在更新"}</span>
        <span className="num text-muted-foreground">
          {d ? `${d.done} / ${d.total}` : "…"}
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded bg-muted">
        <div className="h-full bg-strategy transition-all" style={{ width: `${ratio * 100}%` }} />
      </div>
      {d && d.messages.length > 0 && (
        <ul className="mt-3 max-h-48 space-y-0.5 overflow-auto text-xs text-muted-foreground">
          {d.messages.map((m, i) => (
            <li key={i}>{m}</li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** 数据管理：本地有哪些股票、数据到哪天、检查结果，以及增量更新。 */
export function DataPage() {
  const qc = useQueryClient()
  const stocks = useQuery({ queryKey: ["stocks"], queryFn: api.stocks })
  const [selected, setSelected] = useState<string | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [running, setRunning] = useState(false)

  const start = useMutation({
    mutationFn: (symbols?: string[]) => api.startUpdate(symbols),
    onSuccess: (r) => {
      setJobId(r.job_id)
      setRunning(true)
    },
  })

  const onDone = useCallback(() => {
    setRunning(false)
    qc.invalidateQueries({ queryKey: ["stocks"] })
    qc.invalidateQueries({ queryKey: ["checks"] })
  }, [qc])

  const rows = stocks.data ?? []
  const current = rows.find((s) => s.symbol === selected) ?? null
  const counts = {
    ok: rows.filter((s) => s.status === "OK").length,
    check: rows.filter((s) => s.status === "CHECK").length,
    bad: rows.filter((s) => s.status === "UNAVAILABLE").length,
  }

  const columns: Column<Stock>[] = [
    {
      title: "股票",
      cell: (s) => (
        <span className="whitespace-nowrap">
          {s.name}
          <span className="ml-1.5 text-xs text-muted-foreground">{s.symbol}</span>
          {s.role === "BENCHMARK" && <span className="ml-1.5 text-xs text-muted-foreground">基准</span>}
        </span>
      ),
    },
    { title: "市场", cell: (s) => MARKET[s.market] },
    {
      title: "区间",
      cell: (s) => (
        <span className="num whitespace-nowrap">
          {s.first_date ? `${s.first_date} 至 ${s.last_date}` : "—"}
        </span>
      ),
    },
    { title: "来源", cell: (s) => <span className="whitespace-nowrap">{sourceText(s.source)}</span> },
    { title: "市盈率", cell: (s) => <ValuationCell stock={s} />, className: "max-w-[260px]" },
    { title: "最近下载", cell: (s) => <span className="num">{s.updated_at ?? "—"}</span> },
    { title: "状态", cell: (s) => <StatusBadge stock={s} /> },
    {
      title: "",
      cell: (s) => (
        <Button
          size="sm"
          variant="ghost"
          disabled={running || start.isPending}
          onClick={(e) => {
            e.stopPropagation()
            start.mutate([s.symbol])
          }}
        >
          更新
        </Button>
      ),
    },
  ]

  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-4 p-6">
      <div className="flex flex-wrap items-end gap-4">
        <div>
          <h1 className="text-xl font-semibold">数据</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            只下载本地缺少的交易日，原始文件只增不改。下载后和第二个来源逐日核对，有问题的地方列在明细里。
          </p>
        </div>
        <Button
          className="ml-auto"
          disabled={running || start.isPending}
          onClick={() => start.mutate(undefined)}
        >
          {running ? "更新中…" : "更新全部"}
        </Button>
      </div>

      {start.isError && (
        <p className="text-sm text-destructive">无法开始更新：{(start.error as Error).message}</p>
      )}
      {jobId && <UpdateProgress key={jobId} jobId={jobId} onDone={onDone} />}

      <section className="rounded-lg border bg-card p-4">
        <div className="mb-3 flex items-baseline gap-4">
          <h2 className="text-sm font-medium">股票和基准</h2>
          {rows.length > 0 && (
            <span className="text-xs text-muted-foreground">
              正常 {counts.ok}，需核对 {counts.check}，不可用 {counts.bad}。点一行看检查明细
            </span>
          )}
        </div>
        {stocks.isError ? (
          <p className="text-sm text-destructive">无法连接后台服务，请先启动接口</p>
        ) : (
          <DataTable
            rows={rows}
            columns={columns}
            rowKey={(s) => s.symbol}
            empty={stocks.isLoading ? "加载中…" : "股票池是空的"}
            onRowClick={(s) => setSelected(s.symbol)}
            isSelected={(s) => s.symbol === selected}
            maxHeight="max-h-none"
          />
        )}
      </section>

      {current && <ChecksPanel key={current.symbol} stock={current} />}
    </div>
  )
}
