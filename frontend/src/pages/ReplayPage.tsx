import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useCallback, useEffect, useMemo, useState } from "react"
import { Link, useSearchParams } from "react-router"

import {
  ApiError,
  api,
  type LossReference,
  type MarkerRow,
  type ReplayAdvance,
  type ReplayBar,
  type ReplayDay,
  type ReplayFinish,
  type ReplayOrderInput,
  type ReplayOrderRow,
  type ReplayState,
} from "@/api/client"
import { KChart } from "@/components/charts/KChart"
import { CompareTable } from "@/components/compare/CompareTable"
import { DiagnosticsPanel } from "@/components/diagnostics/DiagnosticsPanel"
import { ExportLinks } from "@/components/ExportLinks"
import { MetricCards } from "@/components/metrics/MetricCards"
import { LossConfirmDialog } from "@/components/replay/LossConfirmDialog"
import { OrderPanel } from "@/components/replay/OrderPanel"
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
import { Textarea } from "@/components/ui/textarea"
import { money, pct, signedPct, toneOf } from "@/lib/format"
import { cn } from "@/lib/utils"

const DEFAULT_CASH = { CN: "300000", US: "30000" } as const
const RANDOM = "__random__"

/** 盲测时图表需要一个时间轴：第 t 天映射成一个固定的假日期，轴上再换回“第 N 天” */
const BASE = Date.UTC(2000, 0, 1)
const OFFSET = 1000
const DAY_MS = 86_400_000

function fakeDate(t: number) {
  return new Date(BASE + (t + OFFSET) * DAY_MS).toISOString().slice(0, 10)
}

function tOfFake(iso: string) {
  return Math.round((Date.parse(iso) - BASE) / DAY_MS) - OFFSET
}

function tLabel(t: number) {
  return t >= 1 ? `第 ${t} 天` : `起点前 ${1 - t} 天`
}

function dayLabel(d: ReplayDay) {
  return d.date ?? tLabel(d.t)
}

function chartBars(bars: ReplayBar[]) {
  return bars.map((b) => ({ ...b, date: b.date ?? fakeDate(b.t) }))
}

const QTY_TEXT: Record<string, (v: number) => string> = {
  SHARES: (v) => `${v} 股`,
  AMOUNT: (v) => `${money(v)}`,
  TARGET_PERCENT: (v) => `买到总资产的 ${pct(v, 0)}`,
  POSITION_PERCENT: (v) => `持仓的 ${pct(v, 0)}`,
}

const STATUS_TEXT: Record<ReplayOrderRow["status"], string> = {
  SUBMITTED: "待生效",
  ACTIVE: "挂单中",
  FILLED: "已成交",
  CANCELLED: "已撤",
  EXPIRED: "已过期",
  REJECTED: "被拒",
}

function orderText(o: ReplayOrderRow) {
  const side = o.side === "BUY" ? "买" : "卖"
  const type = o.order_type === "LIMIT" ? `限价 ${o.limit_price}` : "开盘价"
  return `${side}，${type}，${QTY_TEXT[o.quantity.kind](Number(o.quantity.value))}`
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="flex flex-col">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className={cn("num text-lg font-medium", tone)}>{value}</span>
    </div>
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

// ---- 开始一次重放 ----

function SetupForm({ onCreated }: { onCreated: (s: ReplayState) => void }) {
  const stocks = useQuery({ queryKey: ["stocks"], queryFn: api.stocks })
  const strategies = useQuery({ queryKey: ["strategies"], queryFn: api.strategies })
  const [symbol, setSymbol] = useState("600519.SH")
  const [start, setStart] = useState("2021-02-18")
  const [random, setRandom] = useState(false)
  const [blind, setBlind] = useState(false)
  const [compare, setCompare] = useState("tpl.my_method")
  const [cash, setCash] = useState("")

  const universe = (stocks.data ?? []).filter((s) => s.role === "UNIVERSE" && s.status !== "UNAVAILABLE")
  const stock = universe.find((s) => s.symbol === symbol)
  const usable = (strategies.data ?? []).filter(
    (s) => !stock || s.market_scope === "ALL" || s.market_scope === stock.market,
  )

  const create = useMutation({
    mutationFn: () =>
      api.createReplay({
        symbol: symbol === RANDOM ? undefined : symbol,
        start: random ? undefined : start,
        random,
        blind,
        compare_strategy_id: compare,
        initial_cash: cash || undefined,
      }),
    onSuccess: onCreated,
  })

  function toggleRandom(v: boolean) {
    setRandom(v)
    if (!v && symbol === RANDOM) setSymbol("600519.SH")
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="r-symbol">股票</Label>
          <Select value={symbol} onValueChange={setSymbol}>
            <SelectTrigger id="r-symbol" className="w-full">
              <SelectValue placeholder={stocks.isLoading ? "加载中…" : "选择股票"} />
            </SelectTrigger>
            <SelectContent>
              {random && <SelectItem value={RANDOM}>随机抽一只</SelectItem>}
              {universe.map((s) => (
                <SelectItem key={s.symbol} value={s.symbol}>
                  {s.name}（{s.symbol}）
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="r-start">从哪天开始</Label>
          <Input
            id="r-start"
            type="date"
            value={start}
            disabled={random}
            onChange={(e) => setStart(e.target.value)}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="r-compare">结束后和哪个策略比</Label>
          <Select value={compare} onValueChange={setCompare}>
            <SelectTrigger id="r-compare" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {usable.map((s) => (
                <SelectItem key={s.id} value={s.id}>
                  {s.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="r-cash">
            初始资金
            <span className="text-muted-foreground">（{stock?.market === "US" ? "美元" : "元"}）</span>
          </Label>
          <Input
            id="r-cash"
            type="number"
            placeholder={DEFAULT_CASH[stock?.market ?? "CN"]}
            value={cash}
            onChange={(e) => setCash(e.target.value)}
          />
        </div>
      </div>
      <div className="flex flex-col gap-2 text-sm">
        <label className="flex items-center gap-2">
          <Checkbox checked={random} onCheckedChange={(v) => toggleRandom(v === true)} />
          随机抽起点（起点前后各留至少一年；股票选“随机抽一只”时连股票一起抽）
        </label>
        <label className="flex items-center gap-2">
          <Checkbox checked={blind} onCheckedChange={(v) => setBlind(v === true)} />
          盲测：隐藏股票名称和日期，结束后揭晓
        </label>
      </div>
      <div className="flex items-center gap-3">
        <Button onClick={() => create.mutate()} disabled={create.isPending || !symbol}>
          {create.isPending ? "准备中…" : "开始重放"}
        </Button>
        {create.isError && (
          <span className="text-sm text-destructive">{(create.error as Error).message}</span>
        )}
      </div>
    </div>
  )
}

function RecentSessions({ onOpen }: { onOpen: (id: string) => void }) {
  const list = useQuery({ queryKey: ["replays"], queryFn: api.replays })
  const rows = list.data ?? []
  if (rows.length === 0) return null
  return (
    <Panel title="最近的重放">
      <DataTable
        rows={rows}
        rowKey={(r) => r.session_id}
        empty=""
        columns={[
          { title: "开始于", cell: (r) => r.created_at.replace("T", " ") },
          { title: "股票", cell: (r) => r.symbol ?? "盲测中" },
          { title: "起点", cell: (r) => r.start ?? "—" },
          { title: "进行到", cell: (r) => r.today ?? "—" },
          { title: "状态", cell: (r) => (r.status === "ACTIVE" ? "进行中" : "已结束") },
          {
            title: "",
            cell: (r) => (
              <Button size="sm" variant="outline" onClick={() => onOpen(r.session_id)}>
                {r.status === "ACTIVE" ? "继续" : "查看结果"}
              </Button>
            ),
            align: "right",
          },
        ]}
      />
    </Panel>
  )
}

// ---- 结束后的结果 ----

function FinishView({ finish, state }: { finish: ReplayFinish; state: ReplayState }) {
  const r = finish.reveal
  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-col gap-2">
        {state.blind && <Badge variant="secondary">盲测揭晓</Badge>}
        <h2 className="text-xl font-semibold">
          {r.name}（{r.symbol}），{r.start} 至 {r.end}
        </h2>
        <p className="text-sm text-muted-foreground">
          三者用同一段行情、同样的初始资金、同样的成交规则和费用。点名称可以在回测页打开详细记录。
        </p>
      </section>
      <Panel title="我的操作、一直拿着、策略：三方对比">
        <CompareTable
          data={{
            parent_run_id: finish.run_id,
            rows: finish.rows,
            skipped: finish.skipped,
            bias_warning:
              "一段行情的结果有偶然性：同样的做法换一段时间可能完全相反。多练几段，看诊断里反复出现的问题。",
          }}
        />
      </Panel>
      <Panel title="指标对照">
        <MetricCards
          strategy={finish.metrics.strategy}
          buyHold={finish.metrics.buy_hold}
          label="我的操作"
        />
      </Panel>
      <Panel title="交易习惯诊断">
        <DiagnosticsPanel diagnostics={finish.diagnostics} />
      </Panel>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-muted-foreground">
          运行编号{" "}
          <Link className="underline" to={`/backtest?run=${finish.run_id}`}>
            {finish.run_id}
          </Link>
        </p>
        <ExportLinks runId={finish.run_id} report tables={["fills", "equity", "rows"]} />
      </div>
    </div>
  )
}

// ---- 进行中的重放 ----

function Session({ id }: { id: string }) {
  const queryClient = useQueryClient()
  const [state, setState] = useState<ReplayState | null>(null)
  const [bars, setBars] = useState<ReplayBar[]>([])
  const [finish, setFinish] = useState<ReplayFinish | null>(null)
  const [pendingSell, setPendingSell] = useState<ReplayOrderInput | null>(null)
  const [reference, setReference] = useState<LossReference | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState("")

  const load = useCallback(async () => {
    const s = await api.replay(id)
    setState(s)
    setBars(s.bars ?? [])
    if (s.status === "FINISHED") setFinish(await api.replayFinish(id))
  }, [id])

  useEffect(() => {
    load().catch((e) => setError((e as Error).message))
  }, [load])

  async function act<T>(fn: () => Promise<T>, after?: (r: T) => void | Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      const r = await fn()
      await after?.(r)
      return r
    } catch (e) {
      if (e instanceof ApiError && e.code === "LOSS_SELL") {
        setReference(e.detail.reference as LossReference)
      } else {
        setError((e as Error).message)
      }
    } finally {
      setBusy(false)
    }
  }

  async function onAdvanced(r: ReplayAdvance) {
    setBars((prev) => [...prev, ...r.bars])
    setState(r.state)
    if (r.finish) {
      setFinish(r.finish)
      if (r.state.blind) await load()
      queryClient.invalidateQueries({ queryKey: ["replays"] })
    }
  }

  const advance = (mode: "DAY" | "DAYS" | "UNTIL_FILL", n?: number) =>
    act(() => api.replayAdvance(id, mode, n), onAdvanced)

  function placeOrder(order: ReplayOrderInput) {
    if (order.side === "SELL") setPendingSell(order)
    act(
      () => api.replayOrder(id, order),
      (r) => {
        setState(r.state)
        setPendingSell(null)
      },
    )
  }

  function confirmSell() {
    if (!pendingSell) return
    const order = { ...pendingSell, confirm_loss: true }
    act(
      () => api.replayOrder(id, order),
      (r) => {
        setState(r.state)
        setPendingSell(null)
        setReference(null)
      },
    )
  }

  const finishNow = () =>
    act(
      () => api.replayFinish(id),
      async (f) => {
        setFinish(f)
        await load()
        queryClient.invalidateQueries({ queryKey: ["replays"] })
      },
    )

  const active = state?.status === "ACTIVE"
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const tag = (e.target as HTMLElement).tagName
      if (["INPUT", "TEXTAREA", "SELECT"].includes(tag) || busy || !active) return
      if (e.key === "ArrowRight") {
        e.preventDefault()
        advance("DAY")
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  })

  const hidden = !!state?.blind && active
  const shownBars = useMemo(() => chartBars(bars), [bars])
  const markers: MarkerRow[] = useMemo(
    () =>
      (state?.fills ?? []).map((f) => ({
        date: f.date ?? fakeDate(f.t),
        side: f.side,
        price: f.price,
        quantity: f.quantity,
        text: f.reason ?? "",
      })),
    [state?.fills],
  )
  const timeLabel = useCallback((iso: string) => tLabel(tOfFake(iso)), [])

  if (!state) {
    return error ? (
      <p className="text-sm text-destructive">{error}</p>
    ) : (
      <p className="text-sm text-muted-foreground">正在打开重放…</p>
    )
  }

  const a = state.account
  const last = bars[bars.length - 1]
  const open = state.orders.filter((o) => o.status === "SUBMITTED" || o.status === "ACTIVE")

  const fillColumns: Column<ReplayState["fills"][number]>[] = [
    { title: "日期", cell: (f) => dayLabel(f) },
    {
      title: "方向",
      cell: (f) => (
        <span className={f.side === "BUY" ? "text-up" : "text-down"}>
          {f.side === "BUY" ? "买入" : "卖出"}
        </span>
      ),
    },
    { title: "成交价", cell: (f) => f.price, align: "right" },
    { title: "数量", cell: (f) => f.quantity, align: "right" },
    { title: "费用", cell: (f) => money(f.fees.total), align: "right" },
    { title: "成交后现金", cell: (f) => money(f.cash_after), align: "right" },
    { title: "理由", cell: (f) => f.reason || "—" },
  ]

  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            {hidden ? "盲测中：股票和日期已隐藏" : `${state.name}（${state.symbol}）`}
            {state.status === "FINISHED" && <Badge variant="secondary">已结束</Badge>}
          </div>
          <h1 className="num text-2xl font-semibold">{dayLabel(state.today)}</h1>
          {last && (
            <span className="num text-sm text-muted-foreground">
              开 {last.open}　高 {last.high}　低 {last.low}　收 {last.close}
              {last.trade_status !== "TRADING" && "　停牌"}
            </span>
          )}
        </div>
        <div className="flex flex-wrap gap-x-8 gap-y-2">
          <Stat
            label="我的收益"
            value={signedPct(a.pnl_pct)}
            tone={toneOf(a.pnl_pct)}
          />
          <Stat
            label="一直拿着"
            value={signedPct(a.buy_hold_pct)}
            tone={toneOf(a.buy_hold_pct)}
          />
          <Stat label="总资产" value={money(a.equity)} />
          <Stat label="现金" value={money(a.cash)} />
          <Stat label="持仓" value={`${a.quantity} 股`} />
          <Stat label="平均成本" value={a.avg_cost ?? "—"} />
          <Stat label="仓位" value={pct(a.position_pct, 0)} />
        </div>
      </section>

      <Panel title="K 线（当时的真实价格，不复权；只显示到今天）">
        <KChart
          bars={shownBars}
          markers={markers}
          height={420}
          ma={[20, 60]}
          timeLabel={hidden ? timeLabel : undefined}
        />
        {active && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button onClick={() => advance("DAY")} disabled={busy || state.at_end}>
              下一天
            </Button>
            <Button variant="secondary" onClick={() => advance("DAYS", 5)} disabled={busy}>
              前进 5 天
            </Button>
            <Button
              variant="secondary"
              onClick={() => advance("UNTIL_FILL")}
              disabled={busy || open.length === 0}
            >
              前进到有成交为止
            </Button>
            <Button variant="outline" onClick={finishNow} disabled={busy} className="ml-auto">
              结束并查看结果
            </Button>
            <span className="w-full text-xs text-muted-foreground">
              键盘右方向键也能推进一天。订单在下一个交易日生效，成交规则和费用与回测完全相同。
            </span>
          </div>
        )}
        {error && <p className="mt-2 text-sm text-destructive">{error}</p>}
      </Panel>

      {active && (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <Panel title="下单">
            <OrderPanel state={state} busy={busy} onSubmit={placeOrder} />
          </Panel>
          <Panel title={`挂单 ${open.length}`}>
            {open.length === 0 ? (
              <p className="text-sm text-muted-foreground">没有挂单。</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {open.map((o) => (
                  <li key={o.order_id} className="flex items-center justify-between gap-2 text-sm">
                    <span>
                      {orderText(o)}
                      <span className="ml-2 text-xs text-muted-foreground">
                        {STATUS_TEXT[o.status]}
                        {o.order_type === "LIMIT" && `，有效 ${o.valid_days} 天`}
                      </span>
                    </span>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={busy}
                      onClick={() =>
                        act(() => api.replayCancel(id, o.order_id), (s) => setState(s))
                      }
                    >
                      撤单
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      )}

      {finish && <FinishView finish={finish} state={state} />}

      <section className="rounded-lg border bg-card p-4">
        <Tabs defaultValue="fills">
          <TabsList>
            <TabsTrigger value="fills">成交 {state.fills.length}</TabsTrigger>
            <TabsTrigger value="orders">全部订单 {state.orders.length}</TabsTrigger>
            <TabsTrigger value="blocked">
              被规则挡住{" "}
              <span className={cn(state.blocked.length > 0 && "text-blocked")}>
                {state.blocked.length}
              </span>
            </TabsTrigger>
            <TabsTrigger value="journal">日记 {state.journal.length}</TabsTrigger>
          </TabsList>
          <TabsContent value="fills" className="pt-3">
            <DataTable
              rows={state.fills}
              columns={fillColumns}
              rowKey={(f) => f.fill_id}
              empty="还没有成交。"
            />
          </TabsContent>
          <TabsContent value="orders" className="pt-3">
            <DataTable
              rows={state.orders}
              rowKey={(o) => o.order_id}
              empty="还没有下过单。"
              columns={[
                { title: "下单日", cell: (o) => o.created_on ?? tLabel(o.created_t) },
                { title: "内容", cell: (o) => orderText(o) },
                { title: "状态", cell: (o) => STATUS_TEXT[o.status] },
                { title: "成交数量", cell: (o) => o.filled_quantity, align: "right" },
                { title: "理由", cell: (o) => o.reason || "—" },
              ]}
            />
          </TabsContent>
          <TabsContent value="blocked" className="pt-3">
            <DataTable
              rows={state.blocked}
              rowKey={(b, i) => `${b.order_id}-${i}`}
              empty="没有订单被挡住。"
              columns={[
                { title: "日期", cell: (b) => dayLabel(b) },
                { title: "订单", cell: (b) => b.order_id },
                { title: "原因", cell: (b) => b.reason_text },
                { title: "说明", cell: (b) => b.detail || "—" },
              ]}
            />
          </TabsContent>
          <TabsContent value="journal" className="flex flex-col gap-3 pt-3">
            <div className="flex flex-col gap-2">
              <Textarea
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="今天为什么买、为什么不卖、心里怎么想的……"
                rows={3}
              />
              <Button
                className="self-start"
                variant="secondary"
                disabled={busy || !note.trim()}
                onClick={() =>
                  act(
                    () => api.replayJournal(id, note),
                    (rows) => {
                      setState((s) => (s ? { ...s, journal: rows } : s))
                      setNote("")
                    },
                  )
                }
              >
                记在{dayLabel(state.today)}
              </Button>
            </div>
            <ul className="flex flex-col gap-2 text-sm">
              {[...state.journal].reverse().map((j, i) => (
                <li key={i} className="border-l-2 pl-3">
                  <div className="text-xs text-muted-foreground">{dayLabel(j)}</div>
                  <div className="whitespace-pre-wrap">{j.text}</div>
                </li>
              ))}
            </ul>
          </TabsContent>
        </Tabs>
      </section>

      <LossConfirmDialog
        reference={reference}
        busy={busy}
        dayLabel={dayLabel}
        onConfirm={confirmSell}
        onCancel={() => {
          setReference(null)
          setPendingSell(null)
        }}
      />
    </div>
  )
}

/**
 * 历史重放：只看到“今天”为止的行情，逐日推进、自己下单。
 * 会话编号写在地址栏里，刷新页面或重启服务后都能接着练。
 */
export function ReplayPage() {
  const [search, setSearch] = useSearchParams()
  const id = search.get("session")
  const queryClient = useQueryClient()

  if (id) {
    return (
      <div className="mx-auto flex max-w-[1400px] flex-col gap-4 p-6">
        <div>
          <Button variant="ghost" size="sm" onClick={() => setSearch({})}>
            ← 换一段重放
          </Button>
        </div>
        <Session key={id} id={id} />
      </div>
    )
  }
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-6 p-6">
      <div className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold">回到过去，自己操作一遍</h1>
        <p className="leading-relaxed text-muted-foreground">
          只看到“今天”为止的 K 线，逐日推进、自己决定买卖，规则和费用与回测完全一样。想在亏损时卖出，会先给你看这只股票过去同等下跌之后的表现。结束后和一直拿着、和你选的策略放在一起比，并给出交易习惯诊断。
        </p>
      </div>
      <Panel title="开始新的重放">
        <SetupForm
          onCreated={(s) => {
            queryClient.invalidateQueries({ queryKey: ["replays"] })
            setSearch({ session: s.session_id })
          }}
        />
      </Panel>
      <RecentSessions onOpen={(sid) => setSearch({ session: sid })} />
    </div>
  )
}
