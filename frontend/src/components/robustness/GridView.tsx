import { useState } from "react"

import type { GridBrief, GridResult, GridRow } from "@/api/client"
import { Button } from "@/components/ui/button"
import { pct, signedPct, toneOf } from "@/lib/format"
import { cn } from "@/lib/utils"

type Axis = GridResult["axes"][number]
type CellKey = "vs_buy_hold" | "total_return" | "max_drawdown" | "round_trips"

const CELL_KEYS: [CellKey, string, string][] = [
  ["vs_buy_hold", "比买入持有", "这组参数的总收益减去一直拿着不动的总收益，正数就是跑赢"],
  ["total_return", "总收益", "从开始到结束一共赚了多少"],
  ["max_drawdown", "最大回撤", "从最高点最多亏回去多少，这通常是实际拿不住的原因"],
  ["round_trips", "交易轮数", "一共完成多少轮建仓到清仓；太少说明这一格的结论不可靠"],
]

function axisValue(axis: Pick<Axis, "type">, v: number) {
  if (axis.type === "percent") return `${Number((v * 100).toPrecision(10))}%`
  return String(v)
}

function paramsText(axes: Axis[], params: Record<string, number> | null | undefined) {
  if (!params) return "—"
  return axes.map((a) => `${a.label} ${axisValue(a, params[a.param])}`).join("，")
}

function cellText(key: CellKey, v: number | null) {
  if (key === "round_trips") return v === null ? "—" : `${v} 轮`
  if (key === "max_drawdown") return pct(v)
  return signedPct(v)
}

/** 正数红、负数绿，颜色深浅按这一列绝对值最大的格子归一 */
function shade(v: number | null, maxAbs: number) {
  if (v === null || maxAbs === 0) return undefined
  const a = Math.min(Math.abs(v) / maxAbs, 1) * 0.35 + 0.05
  return v > 0 ? `rgba(217, 54, 62, ${a})` : v < 0 ? `rgba(47, 158, 68, ${a})` : undefined
}

function Cell({ row, k, maxAbs }: { row: GridRow | undefined; k: CellKey; maxAbs: number }) {
  if (!row) return <td className="border px-2 py-1.5 text-center text-muted-foreground">不可用</td>
  const v = row[k]
  const colored = k === "vs_buy_hold" || k === "total_return"
  return (
    <td
      className={cn(
        "num border px-2 py-1.5 text-right tabular-nums",
        row.is_current && "outline-2 -outline-offset-2 outline-foreground font-semibold",
      )}
      style={{ background: colored ? shade(v, maxAbs) : undefined }}
      title={`总收益 ${signedPct(row.total_return)}，比买入持有 ${signedPct(row.vs_buy_hold)}，最大回撤 ${pct(row.max_drawdown)}，交易 ${row.round_trips} 轮，资金不足 ${row.no_money} 次`}
    >
      {cellText(k, v)}
      {row.is_current && <span className="ml-1 text-[10px] font-normal text-muted-foreground">当前</span>}
    </td>
  )
}

function Table({ data, k }: { data: GridResult; k: CellKey }) {
  const [a, b] = data.axes
  const find = (pa: number, pb?: number) =>
    data.rows.find((r) => r.params[a.param] === pa && (b === undefined || r.params[b.param] === pb))
  const maxAbs = Math.max(0, ...data.rows.map((r) => Math.abs((r[k] as number | null) ?? 0)))
  if (!b) {
    return (
      <table className="border-collapse text-sm">
        <thead>
          <tr>
            <th className="px-2 py-1 text-left font-normal text-muted-foreground">{a.label}</th>
            {a.values.map((v) => (
              <th key={v} className="num px-2 py-1 text-right font-normal">
                {axisValue(a, v)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <td className="px-2 py-1 text-muted-foreground">{CELL_KEYS.find(([x]) => x === k)?.[1]}</td>
            {a.values.map((v) => (
              <Cell key={v} row={find(v)} k={k} maxAbs={maxAbs} />
            ))}
          </tr>
        </tbody>
      </table>
    )
  }
  return (
    <table className="border-collapse text-sm">
      <thead>
        <tr>
          <th className="px-2 py-1 text-left text-xs font-normal text-muted-foreground">
            {a.label} ↓ ／ {b.label} →
          </th>
          {b.values.map((v) => (
            <th key={v} className="num px-2 py-1 text-right font-normal">
              {axisValue(b, v)}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {a.values.map((va) => (
          <tr key={va}>
            <th className="num px-2 py-1 text-left font-normal">{axisValue(a, va)}</th>
            {b.values.map((vb) => (
              <Cell key={vb} row={find(va, vb)} k={k} maxAbs={maxAbs} />
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** 相邻格只写和当前不同的那个参数 */
function neighborLabel(axes: Axis[], current: Record<string, number>, n: GridBrief) {
  const changed = axes.filter((a) => n.params[a.param] !== current[a.param])
  if (changed.length === 0) return `现在的参数（${paramsText(axes, n.params)}）`
  return changed.map((a) => `${a.label}改成 ${axisValue(a, n.params[a.param])}`).join("，")
}

function Neighbor({ data, n }: { data: GridResult; n: GridBrief }) {
  return (
    <li className="flex justify-between gap-4 border-t py-1 first:border-t-0">
      <span>{neighborLabel(data.axes, data.current, n)}</span>
      <span className={cn("num shrink-0 tabular-nums", toneOf(n.vs_buy_hold))}>
        {signedPct(n.vs_buy_hold)}
      </span>
    </li>
  )
}

/** 参数网格的结果：汇总、网格表、当前参数周围、前后两段检验、逐年表现 */
export function GridView({ data }: { data: GridResult }) {
  const [k, setK] = useState<CellKey>("vs_buy_hold")
  const s = data.summary
  const h = data.halves
  const y = data.yearly
  return (
    <div className="flex flex-col gap-5">
      {(data.notes ?? []).length > 0 && (
        <ul className="flex flex-col gap-0.5 text-sm text-muted-foreground">
          {data.notes?.map((n) => <li key={n}>{n}</li>)}
        </ul>
      )}
      <section className="flex flex-col gap-1.5">
        {s.count === 0 ? (
          <p className="text-lg">没有哪组参数算出了比买入持有的结果，无法汇总。</p>
        ) : (
          <>
            <p className="text-lg">
              {s.count} 组参数里，有 {s.beat_count} 组跑赢一直拿着不动（{pct(s.beat_ratio, 0)}）。
            </p>
            <p className="text-sm text-muted-foreground">
              比买入持有的中位数 {signedPct(s.vs_buy_hold_median)}，一半的组合落在{" "}
              {signedPct(s.vs_buy_hold_q1)} 到 {signedPct(s.vs_buy_hold_q3)} 之间。
            </p>
          </>
        )}
        {s.best && (
          <div className="mt-1 border-l-2 border-blocked/60 pl-3 text-sm">
            <p>
              最好的一组：{paramsText(data.axes, s.best.params)}，比买入持有{" "}
              <span className={toneOf(s.best.vs_buy_hold)}>{signedPct(s.best.vs_buy_hold)}</span>。
            </p>
            <p className="text-muted-foreground">{data.bias_warning}</p>
          </div>
        )}
      </section>

      <section className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm text-muted-foreground">格子里显示</span>
          {CELL_KEYS.map(([key, label]) => (
            <Button
              key={key}
              size="sm"
              variant={k === key ? "secondary" : "ghost"}
              onClick={() => setK(key)}
            >
              {label}
            </Button>
          ))}
        </div>
        <div className="overflow-x-auto">
          <Table data={data} k={k} />
        </div>
        <p className="text-xs text-muted-foreground">
          {CELL_KEYS.find(([x]) => x === k)?.[1]}：{CELL_KEYS.find(([x]) => x === k)?.[2]}。
          加粗框是现在用的参数，鼠标停在格子上能看到这组参数的全部数字。
        </p>
        {data.skipped.length > 0 && (
          <ul className="text-xs text-muted-foreground">
            {data.skipped.map((x) => (
              <li key={JSON.stringify(x.params)}>
                没跑：{paramsText(data.axes, x.params)}——{x.reason}
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="grid gap-5 lg:grid-cols-2">
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">现在的参数和它旁边的参数</h3>
          <p className="text-xs text-muted-foreground">
            旁边的参数也差不多好，结果才不像是碰巧；如果只有这一格好、旁边都差，要当心。
          </p>
          <ul className="flex flex-col text-sm">
            <li className="flex justify-between gap-4 pb-1 text-xs text-muted-foreground">
              <span>参数</span>
              <span>比买入持有</span>
            </li>
            {data.neighbors.map((n) => (
              <Neighbor key={n.where} data={data} n={n} />
            ))}
          </ul>
        </section>

        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">前后两段检验</h3>
          {h.first_best ? (
            <div className="flex flex-col gap-1 text-sm">
              <p className="text-xs text-muted-foreground">
                把区间按交易日对半分，以 {h.split_date} 为界，两段各自从空仓开始回测。只看前半段挑出最好的参数，再看它在没见过的后半段表现如何。
              </p>
              <p>前半段最好的一组：{paramsText(data.axes, h.first_best)}</p>
              <p>
                前半段比买入持有{" "}
                <span className={toneOf(h.first_best_first?.vs_buy_hold)}>
                  {signedPct(h.first_best_first?.vs_buy_hold)}
                </span>
                ，后半段{" "}
                <span className={toneOf(h.first_best_second?.vs_buy_hold)}>
                  {signedPct(h.first_best_second?.vs_buy_hold)}
                </span>
              </p>
              <p>
                它在后半段 {h.second_count} 组里排第 {h.second_rank}。
              </p>
              <p className="text-xs text-muted-foreground">
                排名越靠前，按历史挑参数越靠得住；这只是一次切分，只能作参考。
              </p>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">{h.note}</p>
          )}
        </section>
      </div>

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">
          现在的参数逐年表现：{y.years} 年里有 {y.beat_years} 年跑赢一直拿着不动
        </h3>
        <div className="overflow-x-auto">
          <table className="border-collapse text-sm">
            <thead>
              <tr className="text-muted-foreground">
                <th className="px-3 py-1 text-left font-normal">年份</th>
                <th className="px-3 py-1 text-right font-normal">策略</th>
                <th className="px-3 py-1 text-right font-normal">买入持有</th>
                <th className="px-3 py-1 text-right font-normal">差</th>
              </tr>
            </thead>
            <tbody>
              {y.rows.map((r) => (
                <tr key={r.year} className="border-t">
                  <td className="px-3 py-1">
                    {r.year}
                    {r.partial && (
                      <span className="ml-1 text-xs text-muted-foreground">（只有 {r.days} 个交易日）</span>
                    )}
                  </td>
                  <td className={cn("num px-3 py-1 text-right", toneOf(r.strategy_return))}>
                    {signedPct(r.strategy_return)}
                  </td>
                  <td className={cn("num px-3 py-1 text-right", toneOf(r.buy_hold_return))}>
                    {signedPct(r.buy_hold_return)}
                  </td>
                  <td className={cn("num px-3 py-1 text-right font-medium", toneOf(r.diff))}>
                    {signedPct(r.diff)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <p className="text-xs text-muted-foreground">{data.pool_warning}</p>
    </div>
  )
}
