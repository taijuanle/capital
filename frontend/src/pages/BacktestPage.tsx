import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useMemo, useState } from "react"
import { Link, useSearchParams } from "react-router"

import { api, type ParamDef, type Run, type Stock, type StrategySummary } from "@/api/client"
import { EquityChart } from "@/components/charts/EquityChart"
import { KChart } from "@/components/charts/KChart"
import { RunComparisons } from "@/components/compare/RunComparisons"
import { DiagnosticsPanel } from "@/components/diagnostics/DiagnosticsPanel"
import { ExportLinks } from "@/components/ExportLinks"
import { FeeSection } from "@/components/FeeSection"
import { FundPlanPanel } from "@/components/metrics/FundPlanPanel"
import { MetricCards } from "@/components/metrics/MetricCards"
import { BlockedTable } from "@/components/trades/BlockedTable"
import { FillsTable } from "@/components/trades/FillsTable"
import { RoundTripsTable } from "@/components/trades/RoundTripsTable"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectSeparator,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { feeOverrides, toFeeInput } from "@/lib/fees"
import { signedPct, toneOf } from "@/lib/format"
import { cn } from "@/lib/utils"

const DEFAULT_CASH = { CN: "300000", US: "30000" } as const

const STRATEGY_GROUPS = [
  ["BUILTIN", "经典策略"],
  ["TEMPLATE", "我的方法模板"],
  ["USER", "我的规则"],
] as const

/** 百分比参数在界面上按“%”填写，提交时换回小数 */
function toInput(def: ParamDef, v: unknown) {
  if (def.type === "percent") return String(Number(((v as number) * 100).toPrecision(10)))
  return String(v)
}

function fromInput(def: ParamDef, s: string): number | string {
  if (def.type === "choice") return s
  const n = Number(s)
  return def.type === "percent" ? n / 100 : n
}

function ParamField({
  name,
  def,
  value,
  onChange,
}: {
  name: string
  def: ParamDef
  value: string
  onChange: (v: string) => void
}) {
  const id = `param-${name}`
  if (def.type === "choice") {
    return (
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={id}>{def.label}</Label>
        <Select value={value} onValueChange={onChange}>
          <SelectTrigger id={id} className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {(def.choices ?? []).map((c) => (
              <SelectItem key={c} value={c}>
                {c}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
    )
  }
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id}>
        {def.label}
        {def.type === "percent" && <span className="text-muted-foreground">（%）</span>}
      </Label>
      <Input
        id={id}
        type="number"
        inputMode="decimal"
        step={def.type === "int" ? 1 : "any"}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </div>
  )
}

function Verdict({ run, stock }: { run: Run; stock?: Stock }) {
  const { metrics, summary } = run.result
  const s = metrics.strategy.find((m) => m.key === "total_return")?.value as number | undefined
  const b = metrics.buy_hold.find((m) => m.key === "total_return")?.value as number | undefined
  const gap = s !== undefined && b !== undefined ? s - b : undefined
  let line = "这段时间没有买入持有的对照数据。"
  if (gap !== undefined) {
    const pts = Math.abs(gap * 100).toFixed(2)
    line =
      Math.abs(gap) < 0.00005
        ? "策略和一直拿着不动的结果一样。"
        : gap > 0
          ? `策略比一直拿着不动多赚 ${pts} 个百分点。`
          : `策略比一直拿着不动少赚 ${pts} 个百分点。`
  }
  return (
    <section className="flex flex-col gap-3">
      <p className="text-sm text-muted-foreground">
        {stock?.name ?? run.symbol}（{run.symbol}）用“{run.strategy_name}”，
        {summary.start_effective} 至 {summary.end}
        {run.request.initial_cash &&
          `，初始资金 ${Number(run.request.initial_cash).toLocaleString("zh-CN")}${
            stock?.market === "US" ? " 美元" : " 元"
          }`}
      </p>
      <div className="flex flex-wrap items-end gap-x-12 gap-y-3">
        <div>
          <div className="text-sm text-muted-foreground">策略总收益</div>
          <div className={cn("num text-5xl font-semibold tracking-tight", toneOf(s))}>
            {signedPct(s)}
          </div>
        </div>
        <div>
          <div className="text-sm text-muted-foreground">一直拿着不动</div>
          <div className={cn("num text-3xl font-medium text-buyhold", b !== undefined && toneOf(b))}>
            {signedPct(b)}
          </div>
        </div>
      </div>
      <p className="text-lg">{line}</p>
      {summary.notes.length > 0 && (
        <ul className="flex flex-col gap-1 border-l-2 border-blocked/60 pl-3 text-sm text-muted-foreground">
          {summary.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
    </section>
  )
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border bg-card p-4">
      <h2 className="mb-3 text-sm font-medium">{title}</h2>
      {children}
    </section>
  )
}

function Results({
  run,
  stock,
  paramDefs,
}: {
  run: Run
  stock?: Stock
  paramDefs?: Record<string, ParamDef>
}) {
  const r = run.result
  const bars = useQuery({
    queryKey: ["bars", run.symbol, r.summary.start_effective, r.summary.end],
    queryFn: () =>
      api.bars(run.symbol, {
        start: r.summary.start_effective ?? undefined,
        end: r.summary.end ?? undefined,
        adjust: "none",
      }),
    enabled: !!r.summary.start_effective,
  })
  const closed = r.round_trips.filter((x) => x.end_date).length
  const [logScale, setLogScale] = useState(false)
  return (
    <div className="flex min-w-0 flex-col gap-6">
      <Verdict run={run} stock={stock} />

      <Panel title="资金曲线：累计收益与仓位">
        <div className="mb-2 flex gap-5 text-xs text-muted-foreground">
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-4 bg-strategy" />
            策略
          </span>
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-4 bg-buyhold" />
            买入持有
          </span>
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-3 bg-strategy/25" />
            仓位占比
          </span>
          <label className="ml-auto flex items-center gap-1.5" title="同样翻一倍在图上高度相同，适合看长时间、涨幅很大的曲线">
            <Checkbox checked={logScale} onCheckedChange={(v) => setLogScale(v === true)} />
            对数坐标
          </label>
        </div>
        <EquityChart
          rows={r.equity}
          initialCash={Number(run.request.initial_cash) || Number(r.equity[0]?.equity)}
          log={logScale}
        />
      </Panel>

      <Panel title="K 线与买卖点（当时的真实价格，不复权）">
        {bars.data ? (
          <KChart bars={bars.data} markers={r.markers} height={440} />
        ) : (
          <p className="py-10 text-sm text-muted-foreground">
            {bars.isError ? "K 线加载失败" : "K 线加载中…"}
          </p>
        )}
      </Panel>

      <Panel title="指标对照">
        <MetricCards strategy={r.metrics.strategy} buyHold={r.metrics.buy_hold} />
      </Panel>

      {r.fund_plan && (
        <Panel title="资金计划使用情况">
          <FundPlanPanel plan={r.fund_plan} fills={r.fills} />
        </Panel>
      )}

      <Panel title="交易习惯诊断">
        <DiagnosticsPanel diagnostics={r.diagnostics} />
      </Panel>

      {run.kind === "BACKTEST" && (
        <section className="rounded-lg border bg-card p-4">
          <RunComparisons
            key={run.run_id}
            run={run}
            stock={stock}
            hasFundPlan={!!r.fund_plan}
            paramDefs={paramDefs}
          />
        </section>
      )}

      <section className="rounded-lg border bg-card p-4">
        <Tabs defaultValue="fills">
          <TabsList>
            <TabsTrigger value="fills">成交 {r.fills.length}</TabsTrigger>
            <TabsTrigger value="rounds">按轮 {closed}</TabsTrigger>
            <TabsTrigger value="blocked">
              被规则挡住 <span className={cn(r.blocked.length > 0 && "text-blocked")}>{r.blocked.length}</span>
            </TabsTrigger>
          </TabsList>
          <TabsContent value="fills" className="pt-3">
            <FillsTable fills={r.fills} />
          </TabsContent>
          <TabsContent value="rounds" className="pt-3">
            <RoundTripsTable rounds={r.round_trips} />
          </TabsContent>
          <TabsContent value="blocked" className="pt-3">
            <BlockedTable blocked={r.blocked} />
          </TabsContent>
        </Tabs>
      </section>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-muted-foreground">
          运行编号 {run.run_id}，引擎版本 {run.engine_version}
        </p>
        <ExportLinks runId={run.run_id} report tables={["fills", "equity"]} />
      </div>
    </div>
  )
}

/** 最近保存的回测，点一条就在右边重新打开，并把左边的设置换成当时那次的。 */
function RecentRuns({ current }: { current: string | null }) {
  const runs = useQuery({
    queryKey: ["runs", "BACKTEST"],
    queryFn: () => api.runs({ kind: "BACKTEST", limit: 8 }),
  })
  const items = runs.data ?? []
  if (runs.isError || (runs.isSuccess && items.length === 0)) return null

  return (
    <section className="flex flex-col gap-2 border-t pt-4">
      <h2 className="text-sm font-medium">最近回测</h2>
      {runs.isLoading ? (
        <p className="text-xs text-muted-foreground">加载中…</p>
      ) : (
        <ul className="flex flex-col gap-1">
          {items.map((r) => (
            <li key={r.run_id}>
              <Link
                to={`/backtest?run=${encodeURIComponent(r.run_id)}`}
                aria-current={r.run_id === current ? "true" : undefined}
                className="flex flex-col rounded-md px-2 py-1.5 text-xs hover:bg-muted aria-[current]:bg-muted"
              >
                <span className="flex justify-between gap-2">
                  <span className="truncate font-medium">
                    {r.symbol} · {r.strategy_name}
                  </span>
                  <span className="shrink-0 tabular-nums">{signedPct(r.total_return)}</span>
                </span>
                <span className="text-muted-foreground">
                  {r.start} 至 {r.end}，比一直拿着 {signedPct(r.vs_buy_hold)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/**
 * 回测页：左边选股票、策略、参数、区间和初始资金；右边展示结果。
 * 结果对应的运行编号写在地址栏里，刷新或分享地址都能重新打开同一次结果。
 */
export function BacktestPage() {
  const queryClient = useQueryClient()
  const [search, setSearch] = useSearchParams()
  const runId = search.get("run")

  const stocks = useQuery({ queryKey: ["stocks"], queryFn: api.stocks })
  const strategies = useQuery({ queryKey: ["strategies"], queryFn: api.strategies })

  const [symbol, setSymbol] = useState("600519.SH")
  const [strategyId, setStrategyId] = useState(search.get("strategy") ?? "builtin.buy_hold")
  const [params, setParams] = useState<Record<string, string>>({})
  const [start, setStart] = useState("")
  const [end, setEnd] = useState("")
  const [cash, setCash] = useState("")
  const [fees, setFees] = useState<Record<string, string>>({})
  const [filledFrom, setFilledFrom] = useState<string | null>(null)

  const universe = (stocks.data ?? []).filter((s) => s.role === "UNIVERSE" && s.status !== "UNAVAILABLE")
  const stock = universe.find((s) => s.symbol === symbol)
  const usable = useMemo(
    () =>
      (strategies.data ?? []).filter(
        (s) => !stock || s.market_scope === "ALL" || s.market_scope === stock.market,
      ),
    [strategies.data, stock],
  )
  const strategy: StrategySummary | undefined = usable.find((s) => s.id === strategyId)

  const detail = useQuery({
    queryKey: ["strategy", strategyId],
    queryFn: () => api.strategy(strategyId),
    enabled: !!strategy,
  })

  const run = useQuery({
    queryKey: ["run", runId],
    queryFn: () => api.run(runId as string),
    enabled: !!runId,
    staleTime: Infinity,
  })

  function pickStrategy(id: string, overrides?: Record<string, unknown>) {
    setStrategyId(id)
    const s = (strategies.data ?? []).find((x) => x.id === id)
    const next: Record<string, string> = {}
    for (const [k, def] of Object.entries(s?.params ?? {})) {
      next[k] = toInput(def, overrides?.[k] ?? def.default)
    }
    setParams(next)
  }

  useEffect(() => {
    if (strategies.data && Object.keys(params).length === 0 && !runId) pickStrategy(strategyId)
  }, [strategies.data])

  useEffect(() => {
    const r = run.data
    if (!r || !strategies.data || filledFrom === r.run_id) return
    setSymbol(r.symbol)
    pickStrategy(r.strategy_id, r.request.params)
    setStart(r.request.start ?? "")
    setEnd(r.request.end ?? "")
    setCash(r.request.initial_cash ? String(Number(r.request.initial_cash)) : "")
    setFees(
      Object.fromEntries(Object.entries(r.request.fees ?? {}).map(([k, v]) => [k, toFeeInput(k, v)])),
    )
    setFilledFrom(r.run_id)
  }, [run.data, strategies.data])

  const submit = useMutation({
    mutationFn: () => {
      const defs = strategy?.params ?? {}
      const overrides: Record<string, number | string> = {}
      for (const [k, def] of Object.entries(defs)) {
        if (params[k] !== undefined && params[k] !== "") overrides[k] = fromInput(def, params[k])
      }
      return api.backtest({
        symbol,
        strategy_id: strategyId,
        start: start || undefined,
        end: end || undefined,
        params: overrides,
        initial_cash: cash || undefined,
        fees: feeOverrides(fees),
      })
    },
    onSuccess: (r) => {
      queryClient.setQueryData(["run", r.run_id], r)
      queryClient.invalidateQueries({ queryKey: ["runs", "BACKTEST"] })
      setFilledFrom(r.run_id)
      setSearch({ run: r.run_id })
    },
  })

  function changeSymbol(v: string) {
    setSymbol(v)
    const next = universe.find((s) => s.symbol === v)
    if (next?.market !== stock?.market) setFees({})
    const ok = (strategies.data ?? []).find(
      (s) => s.id === strategyId && (s.market_scope === "ALL" || s.market_scope === next?.market),
    )
    if (!ok) pickStrategy("builtin.buy_hold")
  }

  const shown = run.data
  const shownStock = (stocks.data ?? []).find((s) => s.symbol === shown?.symbol)

  return (
    <div className="mx-auto grid max-w-[1400px] gap-8 p-6 lg:grid-cols-[300px_minmax(0,1fr)]">
      <aside className="flex flex-col gap-5 lg:sticky lg:top-6 lg:self-start">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="symbol">股票</Label>
          <Select value={symbol} onValueChange={changeSymbol}>
            <SelectTrigger id="symbol" className="w-full">
              <SelectValue placeholder={stocks.isLoading ? "加载中…" : "选择股票"} />
            </SelectTrigger>
            <SelectContent>
              {universe.map((s) => (
                <SelectItem key={s.symbol} value={s.symbol}>
                  {s.name}（{s.symbol}）
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {stock && (
            <span className="text-xs text-muted-foreground">
              本地数据 {stock.first_date} 至 {stock.last_date}
            </span>
          )}
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="strategy">策略</Label>
          <Select value={strategy ? strategyId : ""} onValueChange={(v) => pickStrategy(v)}>
            <SelectTrigger id="strategy" className="w-full">
              <SelectValue placeholder={strategies.isLoading ? "加载中…" : "选择策略"} />
            </SelectTrigger>
            <SelectContent>
              {STRATEGY_GROUPS.map(([origin, label], i) => {
                const items = usable.filter((s) => s.origin === origin)
                if (items.length === 0) return null
                return (
                  <SelectGroup key={origin}>
                    {i > 0 && <SelectSeparator />}
                    <SelectLabel>{label}</SelectLabel>
                    {items.map((s) => (
                      <SelectItem key={s.id} value={s.id}>
                        {s.name}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                )
              })}
            </SelectContent>
          </Select>
          {strategy && (
            <p className="text-xs leading-relaxed text-muted-foreground">{strategy.summary}</p>
          )}
          {strategy && stock && strategy.needs_valuation.length > 0 && !stock.has_valuation && (
            <p className="text-xs leading-relaxed text-destructive">
              这个策略要用市盈率，{stock.name}没有：
              {stock.valuation_note ?? "本地还没有估值数据，请先到数据页更新"}
            </p>
          )}
          {detail.data?.guide.market_fit && (
            <p className="text-xs leading-relaxed text-muted-foreground">
              {detail.data.guide.market_fit}
            </p>
          )}
          {strategy && (
            <div className="flex gap-3 text-xs">
              <Link className="underline underline-offset-2" to={`/guide?id=${encodeURIComponent(strategy.id)}`}>
                完整说明
              </Link>
              <Link
                className="underline underline-offset-2"
                to={
                  strategy.origin === "USER"
                    ? `/rules?id=${encodeURIComponent(strategy.id)}`
                    : `/rules?from=${encodeURIComponent(strategy.id)}`
                }
              >
                {strategy.origin === "USER" ? "修改这条规则" : "复制后修改"}
              </Link>
            </div>
          )}
        </div>

        {strategy && Object.keys(strategy.params).length > 0 && (
          <div className="flex flex-col gap-3">
            {Object.entries(strategy.params).map(([k, def]) => (
              <ParamField
                key={k}
                name={k}
                def={def}
                value={params[k] ?? ""}
                onChange={(v) => setParams((p) => ({ ...p, [k]: v }))}
              />
            ))}
          </div>
        )}

        <div className="grid grid-cols-2 gap-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="start">开始</Label>
            <Input id="start" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="end">结束</Label>
            <Input id="end" type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
          </div>
          <span className="col-span-2 -mt-1 text-xs text-muted-foreground">
            留空时从默认起始日跑到本地数据的最后一天
          </span>
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="cash">
            初始资金
            <span className="text-muted-foreground">（{stock?.market === "US" ? "美元" : "元"}）</span>
          </Label>
          <Input
            id="cash"
            type="number"
            inputMode="decimal"
            placeholder={DEFAULT_CASH[stock?.market ?? "CN"]}
            value={cash}
            onChange={(e) => setCash(e.target.value)}
          />
        </div>

        {stock && <FeeSection market={stock.market} value={fees} onChange={setFees} />}

        <Button
          size="lg"
          onClick={() => submit.mutate()}
          disabled={submit.isPending || !stock || !strategy}
        >
          {submit.isPending ? "正在回测…" : "运行回测"}
        </Button>
        {submit.isError && (
          <p className="text-sm text-destructive">{(submit.error as Error).message}</p>
        )}
        {(stocks.isError || strategies.isError) && (
          <p className="text-sm text-destructive">无法连接后台服务，请先启动接口</p>
        )}

        <RecentRuns current={runId} />
      </aside>

      <main className="min-w-0">
        {shown ? (
          <Results
            run={shown}
            stock={shownStock}
            paramDefs={(strategies.data ?? []).find((s) => s.id === shown.strategy_id)?.params}
          />
        ) : run.isLoading ? (
          <p className="text-sm text-muted-foreground">正在打开运行记录…</p>
        ) : run.isError ? (
          <p className="text-sm text-destructive">{(run.error as Error).message}</p>
        ) : (
          <div className="flex max-w-xl flex-col gap-3 pt-2">
            <h1 className="text-2xl font-semibold">这套做法，比一直拿着更好吗？</h1>
            <p className="leading-relaxed text-muted-foreground">
              在左边选一只股票和一个策略，用本地真实的历史行情从头跑一遍。结果会把策略和“同一天全仓买入、一直不动”放在一起比，告诉你多赚还是少赚、回撤多深、每一笔为什么买卖、哪些单子被涨跌停或不够一手挡住。
            </p>
          </div>
        )}
      </main>
    </div>
  )
}
