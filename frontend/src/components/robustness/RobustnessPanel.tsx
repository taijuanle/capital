import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { api, type GridAxisInput, type ParamDef, type Run } from "@/api/client"
import { ExportLinks } from "@/components/ExportLinks"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

import { GridView } from "./GridView"

const MAX_COMBOS = 200
const NONE = "__none__"

/** 界面上的轴：百分比参数按“%”填写 */
interface AxisDraft {
  param: string
  from: string
  to: string
  step: string
}

function scale(def: ParamDef) {
  return def.type === "percent" ? 100 : 1
}

function tidy(n: number) {
  return String(Number(n.toPrecision(10)))
}

/** 默认以当前值为中心，左右各两档 */
function defaultAxis(param: string, def: ParamDef, current: number): AxisDraft {
  const k = scale(def)
  const cur = current * k
  let step: number
  if (def.type === "int") step = Math.max(1, Math.round(cur / 5))
  else if (def.type === "percent") step = cur >= 10 ? 5 : 1
  else step = Math.max(Number((cur / 5).toPrecision(1)), 0.01)
  const lo = def.min !== null ? def.min * k : -Infinity
  const hi = def.max !== null ? def.max * k : Infinity
  // 碰到参数上下限时少取几档，保证当前值仍在网格上
  const down = Math.min(2, Math.floor((cur - lo) / step + 1e-9))
  const up = Math.min(2, Math.floor((hi - cur) / step + 1e-9))
  return {
    param,
    from: tidy(cur - down * step),
    to: tidy(cur + up * step),
    step: tidy(step),
  }
}

/** 与后端展开网格的方式一致：整数参数步长不足 1 按 1，取整后去重，并加上现在的值 */
function count(a: AxisDraft, def: ParamDef, current: number) {
  const from = Number(a.from)
  const to = Number(a.to)
  let step = Number(a.step)
  if (!(step > 0) || !(to >= from)) return 0
  if (def.type === "int" && step < 1) step = 1
  const n = Math.floor((to - from) / step + 1e-9) + 1
  if (n > MAX_COMBOS * 10) return n
  const key = (v: number) => (def.type === "int" ? String(Math.round(v)) : tidy(v))
  const values = new Set(Array.from({ length: n }, (_, i) => key(from + step * i)))
  values.add(key(current * scale(def)))
  return values.size
}

function toInput(a: AxisDraft, def: ParamDef): GridAxisInput {
  const k = scale(def)
  return { param: a.param, from: Number(a.from) / k, to: Number(a.to) / k, step: Number(a.step) / k }
}

/** 回测结果下方的“参数稳健性”：选一两个参数各给一个范围，逐个组合回测 */
export function RobustnessPanel({ run, defs }: { run: Run; defs: Record<string, ParamDef> }) {
  const numeric = Object.entries(defs).filter(([, d]) => d.type !== "choice")
  const currentOf = (p: string) => Number(run.request.params?.[p] ?? defs[p].default)
  const [axes, setAxes] = useState<AxisDraft[]>(() =>
    numeric.slice(0, 2).map(([p, d]) => defaultAxis(p, d, currentOf(p))),
  )
  const [jobId, setJobId] = useState<string | null>(null)
  const queryClient = useQueryClient()

  const start = useMutation({
    mutationFn: () =>
      api.startGrid({
        symbol: run.request.symbol,
        strategy_id: run.request.strategy_id,
        start: run.request.start ?? undefined,
        end: run.request.end ?? undefined,
        params: run.request.params,
        initial_cash: run.request.initial_cash ?? undefined,
        fees: run.request.fees,
        axes: axes.map((a) => toInput(a, defs[a.param])),
      }),
    onSuccess: (r) => {
      setOpened(null)
      setJobId(r.job_id)
    },
  })
  const job = useQuery({
    queryKey: ["grid-job", jobId],
    queryFn: async () => {
      const j = await api.gridJob(jobId as string)
      if (j.status === "DONE") {
        queryClient.invalidateQueries({ queryKey: ["runs", "ROBUSTNESS", run.symbol] })
      }
      return j
    },
    enabled: !!jobId,
    refetchInterval: (q) => (q.state.data?.status === "RUNNING" || !q.state.data ? 700 : false),
  })
  const [opened, setOpened] = useState<string | null>(null)
  const earlier = useQuery({
    queryKey: ["runs", "ROBUSTNESS", run.symbol],
    queryFn: () => api.runs({ kind: "ROBUSTNESS", symbol: run.symbol, limit: 20 }),
  })
  const previous = (earlier.data ?? []).filter((r) => r.strategy_id === run.strategy_id).slice(0, 5)
  const finished = job.data?.status === "DONE" ? job.data.run_id : undefined
  const runId = opened ?? finished
  const result = useQuery({
    queryKey: ["grid-run", runId],
    queryFn: () => api.gridRun(runId as string),
    enabled: !!runId,
    staleTime: Infinity,
  })

  if (numeric.length === 0) {
    return <p className="pt-3 text-sm text-muted-foreground">这个策略没有可以调的数值参数。</p>
  }

  const countOf = (a: AxisDraft) => count(a, defs[a.param], currentOf(a.param))
  const total = axes.reduce((n, a) => n * countOf(a), 1)
  const running = start.isPending || job.data?.status === "RUNNING"

  function update(i: number, patch: Partial<AxisDraft>) {
    setAxes((prev) => prev.map((a, j) => (j === i ? { ...a, ...patch } : a)))
  }
  function pickParam(i: number, p: string) {
    if (p === NONE) {
      setAxes((prev) => prev.filter((_, j) => j !== i))
      return
    }
    update(i, defaultAxis(p, defs[p], currentOf(p)))
  }
  function addAxis() {
    const used = new Set(axes.map((a) => a.param))
    const next = numeric.find(([p]) => !used.has(p))
    if (next) setAxes((prev) => [...prev, defaultAxis(next[0], next[1], currentOf(next[0]))])
  }

  return (
    <div className="flex flex-col gap-4 pt-3">
      <p className="max-w-2xl text-sm text-muted-foreground">
        选一到两个参数，各给起点、终点和步长，把范围内的每种组合都回测一遍。用来回答“这组参数的好结果是不是碰巧”：看有多少组合跑赢买入持有、现在这组旁边的参数是否也不错、只用前半段挑参数到后半段还灵不灵。
      </p>
      <div className="flex flex-col gap-3">
        {axes.map((a, i) => {
          const def = defs[a.param]
          const unit = def.type === "percent" ? "%" : ""
          const others = new Set(axes.filter((_, j) => j !== i).map((x) => x.param))
          return (
            <div key={i} className="flex flex-wrap items-end gap-3">
              <div className="flex w-64 flex-col gap-1">
                <span className="text-xs text-muted-foreground">参数 {i + 1}</span>
                <Select value={a.param} onValueChange={(v) => pickParam(i, v)}>
                  <SelectTrigger className="w-full" aria-label={`参数 ${i + 1}`}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {numeric
                      .filter(([p]) => !others.has(p))
                      .map(([p, d]) => (
                        <SelectItem key={p} value={p}>
                          {d.label}
                        </SelectItem>
                      ))}
                    {axes.length > 1 && <SelectItem value={NONE}>不用这个参数</SelectItem>}
                  </SelectContent>
                </Select>
              </div>
              {(["from", "to", "step"] as const).map((f) => (
                <label key={f} className="flex w-24 flex-col gap-1">
                  <span className="text-xs text-muted-foreground">
                    {{ from: "起点", to: "终点", step: "步长" }[f]}
                    {unit && `（${unit}）`}
                  </span>
                  <Input
                    type="number"
                    inputMode="decimal"
                    step="any"
                    value={a[f]}
                    onChange={(e) => update(i, { [f]: e.target.value })}
                  />
                </label>
              ))}
              <span className="pb-2 text-xs text-muted-foreground">
                现在 {tidy(currentOf(a.param) * scale(def))}
                {unit}，{countOf(a)} 个取值
              </span>
            </div>
          )
        })}
        {axes.length < 2 && numeric.length > 1 && (
          <div>
            <Button variant="ghost" size="sm" onClick={addAxis}>
              再加一个参数
            </Button>
          </div>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="outline"
          onClick={() => start.mutate()}
          disabled={running || total === 0 || total > MAX_COMBOS}
        >
          {running ? "正在逐个回测…" : result.data ? "重新运行" : "开始"}
        </Button>
        <span className="text-sm text-muted-foreground">
          约 {total} 个组合
          {total > MAX_COMBOS && `，超过上限 ${MAX_COMBOS} 个，请加大步长或缩小范围`}
          {total > 0 && total <= MAX_COMBOS && "（含现在的参数；不合法的组合会跳过）"}
        </span>
      </div>
      {job.data?.status === "RUNNING" && (
        <div className="flex max-w-md flex-col gap-1">
          <div className="h-2 overflow-hidden rounded bg-muted">
            <div
              className="h-full bg-strategy transition-all"
              style={{ width: `${(job.data.done / Math.max(job.data.total, 1)) * 100}%` }}
            />
          </div>
          <span className="text-xs text-muted-foreground">
            已完成 {job.data.done} / {job.data.total} 组，每组跑整个区间和前后两段共三次
          </span>
        </div>
      )}
      {start.isError && <p className="text-sm text-destructive">{start.error.message}</p>}
      {job.data?.status === "FAILED" && (
        <p className="text-sm text-destructive">网格运行失败：{job.data.message}</p>
      )}
      {job.isError && <p className="text-sm text-destructive">{job.error.message}</p>}
      {previous.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
          <span>这只股票和策略以前跑过的网格：</span>
          {previous.map((r) => (
            <button
              key={r.run_id}
              type="button"
              className="underline underline-offset-2 hover:text-foreground aria-[current]:font-medium aria-[current]:text-foreground"
              aria-current={r.run_id === runId ? "true" : undefined}
              onClick={() => setOpened(r.run_id)}
            >
              {r.created_at.slice(0, 16).replace("T", " ")}
            </button>
          ))}
        </div>
      )}
      {result.data && (
        <>
          {opened && (
            <p className="text-xs text-muted-foreground">
              正在看 {result.data.created_at.slice(0, 16).replace("T", " ")} 跑的网格，参数范围以表头为准。
            </p>
          )}
          <GridView data={result.data.result} />
          <ExportLinks runId={result.data.run_id} report tables={["rows"]} />
        </>
      )}
    </div>
  )
}
