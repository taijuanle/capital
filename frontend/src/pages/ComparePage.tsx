import { useMutation, useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { useNavigate } from "react-router"

import { api, type CompareResult, type CompareRow, type Stock } from "@/api/client"
import { ExportLinks } from "@/components/ExportLinks"
import { DataTable, type Column } from "@/components/trades/DataTable"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { pct, signedPct, toneOf } from "@/lib/format"
import { cn } from "@/lib/utils"

type Scope = "ALL_CN" | "ALL_US" | "PICK"
type SortKey = "label" | "total_return" | "cagr" | "vs_buy_hold" | "max_drawdown" | "sharpe"

const DEFAULT_STRATEGIES = ["tpl.my_method", "tpl.old_habit", "builtin.buy_hold"]

function metric(r: CompareRow, key: string): number | null {
  if (key === "vs_buy_hold") return r.vs_buy_hold
  const v = r.metrics.find((m) => m.key === key)?.value
  return typeof v === "number" ? v : null
}

function sortRows(rows: CompareRow[], key: SortKey, desc: boolean) {
  const out = [...rows]
  out.sort((a, b) => {
    if (key === "label") return desc ? b.label.localeCompare(a.label) : a.label.localeCompare(b.label)
    const x = metric(a, key)
    const y = metric(b, key)
    if (x === null && y === null) return 0
    if (x === null) return 1 // 没有数值的始终排在最后
    if (y === null) return -1
    return desc ? y - x : x - y
  })
  return out
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label>{label}</Label>
      {children}
    </div>
  )
}

function RangeFields({
  start,
  end,
  setStart,
  setEnd,
}: {
  start: string
  end: string
  setStart: (v: string) => void
  setEnd: (v: string) => void
}) {
  return (
    <>
      <Field label="开始">
        <Input type="date" className="w-40" value={start} onChange={(e) => setStart(e.target.value)} />
      </Field>
      <Field label="结束（不填为最新）">
        <Input type="date" className="w-40" value={end} onChange={(e) => setEnd(e.target.value)} />
      </Field>
    </>
  )
}

function ResultTable({ data, byStock }: { data: CompareResult; byStock: boolean }) {
  const navigate = useNavigate()
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({
    key: "total_return",
    desc: true,
  })
  const rows = sortRows(data.rows, sort.key, sort.desc)

  function header(key: SortKey, text: string, right = false) {
    const active = sort.key === key
    return (
      <button
        type="button"
        className={cn(
          "inline-flex items-center gap-1 hover:text-foreground",
          right && "flex-row-reverse",
          active && "text-foreground",
        )}
        onClick={() =>
          setSort((s) => ({ key, desc: s.key === key ? !s.desc : key !== "label" }))
        }
      >
        {text}
        <span className="w-2 text-[10px]">{active ? (sort.desc ? "▼" : "▲") : ""}</span>
      </button>
    )
  }

  const columns: Column<CompareRow>[] = [
    {
      title: "名称",
      header: header("label", byStock ? "股票" : "策略"),
      cell: (r) => (
        <span className="whitespace-nowrap">
          {r.label}
          {r.symbol && <span className="ml-1.5 text-xs text-muted-foreground">{r.symbol}</span>}
        </span>
      ),
    },
    ...(byStock
      ? [
          {
            title: "实际开始",
            cell: (r: CompareRow) => (
              <span className="inline-flex items-center gap-2 whitespace-nowrap">
                <span className="num">{r.start_effective ?? "—"}</span>
                {r.late_start && (
                  <Badge variant="outline" title="上市晚于所选开始日期，从上市后第一个交易日开始">
                    上市较晚
                  </Badge>
                )}
              </span>
            ),
          },
        ]
      : []),
    {
      title: "总收益",
      header: header("total_return", "总收益", true),
      cell: (r) => <span className={toneOf(metric(r, "total_return"))}>{signedPct(metric(r, "total_return"))}</span>,
      align: "right",
    },
    {
      title: "年化",
      header: header("cagr", "年化", true),
      cell: (r) => <span className={toneOf(metric(r, "cagr"))}>{signedPct(metric(r, "cagr"))}</span>,
      align: "right",
    },
    {
      title: "比买入持有",
      header: header("vs_buy_hold", "比买入持有", true),
      cell: (r) => <span className={toneOf(r.vs_buy_hold)}>{signedPct(r.vs_buy_hold)}</span>,
      align: "right",
    },
    {
      title: "最大回撤",
      header: header("max_drawdown", "最大回撤", true),
      cell: (r) => pct(metric(r, "max_drawdown")),
      align: "right",
    },
    {
      title: "夏普",
      header: header("sharpe", "夏普", true),
      cell: (r) => {
        const v = metric(r, "sharpe")
        return v === null ? "—" : v.toFixed(2)
      },
      align: "right",
    },
    { title: "买入笔数", cell: (r) => r.buy_count, align: "right" },
    { title: "卖出笔数", cell: (r) => r.sell_count, align: "right" },
  ]

  return (
    <section className="flex flex-col gap-3 rounded-lg border bg-card p-4">
      <p className="border-l-2 border-blocked/60 pl-3 text-sm leading-relaxed text-muted-foreground">
        {data.bias_warning}
      </p>
      <p className="text-xs text-muted-foreground">
        点表头排序，点一行打开这次回测的完整结果。回撤为负数，越接近 0 越好。
      </p>
      <DataTable
        rows={rows}
        columns={columns}
        rowKey={(r) => r.run_id}
        empty="没有可对比的结果。"
        onRowClick={(r) => navigate(`/backtest?run=${r.run_id}`)}
        maxHeight="max-h-none"
      />
      {(data.skipped ?? []).length > 0 && (
        <ul className="text-xs text-muted-foreground">
          {data.skipped!.map((s) => (
            <li key={s}>未参与对比：{s}</li>
          ))}
        </ul>
      )}
      <ExportLinks runId={data.parent_run_id} tables={["rows"]} />
    </section>
  )
}

function StocksForm({
  stocks,
  onResult,
}: {
  stocks: Stock[]
  onResult: (r: CompareResult) => void
}) {
  const strategies = useQuery({ queryKey: ["strategies"], queryFn: api.strategies })
  const [strategy, setStrategy] = useState("tpl.my_method")
  const [scope, setScope] = useState<Scope>("ALL_CN")
  const [picked, setPicked] = useState<string[]>([])
  const [start, setStart] = useState("2020-08-03")
  const [end, setEnd] = useState("")
  const run = useMutation({
    mutationFn: () =>
      api.compareStocks({
        symbols: scope === "PICK" ? picked : scope,
        strategy_id: strategy,
        start: start || undefined,
        end: end || undefined,
      }),
    onSuccess: onResult,
  })

  const universe = stocks.filter((s) => s.role === "UNIVERSE" && s.status !== "UNAVAILABLE")
  const toggle = (sym: string, on: boolean) =>
    setPicked((p) => (on ? [...p, sym] : p.filter((x) => x !== sym)))

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-4">
        <Field label="策略">
          <Select value={strategy} onValueChange={setStrategy}>
            <SelectTrigger className="w-56">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {(strategies.data ?? []).map((s) => (
                <SelectItem key={s.id} value={s.id}>
                  {s.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <Field label="股票">
          <Select value={scope} onValueChange={(v) => setScope(v as Scope)}>
            <SelectTrigger className="w-40">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL_CN">全部 A 股</SelectItem>
              <SelectItem value="ALL_US">全部美股</SelectItem>
              <SelectItem value="PICK">自己选</SelectItem>
            </SelectContent>
          </Select>
        </Field>
        <RangeFields start={start} end={end} setStart={setStart} setEnd={setEnd} />
        <Button
          onClick={() => run.mutate()}
          disabled={run.isPending || (scope === "PICK" && picked.length === 0)}
        >
          {run.isPending ? "对比中…" : "开始对比"}
        </Button>
      </div>
      {scope === "PICK" && (
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {universe.map((s) => (
            <label key={s.symbol} className="flex items-center gap-1.5 text-sm">
              <Checkbox
                checked={picked.includes(s.symbol)}
                onCheckedChange={(v) => toggle(s.symbol, v === true)}
              />
              {s.name}
            </label>
          ))}
        </div>
      )}
      {run.isPending && (
        <p className="text-sm text-muted-foreground">每只股票跑一次完整回测，全部 A 股约需 10 秒。</p>
      )}
      {run.isError && <p className="text-sm text-destructive">{(run.error as Error).message}</p>}
    </div>
  )
}

function StrategiesForm({
  stocks,
  onResult,
}: {
  stocks: Stock[]
  onResult: (r: CompareResult) => void
}) {
  const strategies = useQuery({ queryKey: ["strategies"], queryFn: api.strategies })
  const [symbol, setSymbol] = useState("600519.SH")
  const [ids, setIds] = useState<string[]>(DEFAULT_STRATEGIES)
  const [start, setStart] = useState("2020-08-03")
  const [end, setEnd] = useState("")
  const run = useMutation({
    mutationFn: () =>
      api.compareStrategies({
        symbol,
        strategy_ids: ids,
        start: start || undefined,
        end: end || undefined,
      }),
    onSuccess: onResult,
  })
  const universe = stocks.filter((s) => s.role === "UNIVERSE" && s.status !== "UNAVAILABLE")
  const market = stocks.find((s) => s.symbol === symbol)?.market
  const toggle = (id: string, on: boolean) =>
    setIds((p) => (on ? [...p, id] : p.filter((x) => x !== id)))

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-4">
        <Field label="股票">
          <Select value={symbol} onValueChange={setSymbol}>
            <SelectTrigger className="w-56">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {universe.map((s) => (
                <SelectItem key={s.symbol} value={s.symbol}>
                  {s.name}（{s.symbol}）
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <RangeFields start={start} end={end} setStart={setStart} setEnd={setEnd} />
        <Button onClick={() => run.mutate()} disabled={run.isPending || ids.length === 0}>
          {run.isPending ? "对比中…" : "开始对比"}
        </Button>
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-2">
        {(strategies.data ?? []).map((s) => {
          const off = s.market_scope !== "ALL" && s.market_scope !== market
          return (
            <label
              key={s.id}
              className={cn("flex items-center gap-1.5 text-sm", off && "text-muted-foreground")}
              title={off ? "只适用于另一个市场，会跳过" : s.summary}
            >
              <Checkbox
                checked={ids.includes(s.id)}
                onCheckedChange={(v) => toggle(s.id, v === true)}
              />
              {s.name}
            </label>
          )
        })}
      </div>
      {run.isError && <p className="text-sm text-destructive">{(run.error as Error).message}</p>}
    </div>
  )
}

/** 策略对比：一个策略跑多只股票，或者一只股票跑多个策略，在一张表里排序比较。 */
export function ComparePage() {
  const stocks = useQuery({ queryKey: ["stocks"], queryFn: api.stocks })
  const [mode, setMode] = useState<"stocks" | "strategies">("stocks")
  const [result, setResult] = useState<{ mode: string; data: CompareResult } | null>(null)
  const list = stocks.data ?? []

  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-4 p-6">
      <div>
        <h1 className="text-xl font-semibold">策略对比</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          看一个方法是普遍有效，还是只对个别股票有效。每一行都是一次完整回测，参数用策略的默认值。
        </p>
      </div>
      <section className="rounded-lg border bg-card p-4">
        <Tabs value={mode} onValueChange={(v) => setMode(v as typeof mode)}>
          <TabsList>
            <TabsTrigger value="stocks">一个策略 × 多只股票</TabsTrigger>
            <TabsTrigger value="strategies">一只股票 × 多个策略</TabsTrigger>
          </TabsList>
          <TabsContent value="stocks" className="pt-4">
            <StocksForm stocks={list} onResult={(data) => setResult({ mode: "stocks", data })} />
          </TabsContent>
          <TabsContent value="strategies" className="pt-4">
            <StrategiesForm
              stocks={list}
              onResult={(data) => setResult({ mode: "strategies", data })}
            />
          </TabsContent>
        </Tabs>
        {stocks.isError && (
          <p className="mt-3 text-sm text-destructive">无法连接后台服务，请先启动接口</p>
        )}
      </section>
      {result && (
        <ResultTable
          key={result.data.parent_run_id}
          data={result.data}
          byStock={result.mode === "stocks"}
        />
      )}
    </div>
  )
}
