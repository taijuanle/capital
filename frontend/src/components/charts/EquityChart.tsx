import { useEffect, useRef } from "react"
import {
  HistogramSeries,
  LineSeries,
  createChart,
  type IChartApi,
  type Time,
} from "lightweight-charts"

import type { EquityRow } from "@/api/client"

const STRATEGY = "#2b59c3"
const BUY_HOLD = "#8a94a6"
const POSITION = "rgba(43,89,195,0.22)"

interface Props {
  rows: EquityRow[]
  initialCash: number
  height?: number
}

const asPct = (v: number) => `${v.toFixed(1)}%`

/**
 * 上方：策略与买入持有的累计收益（相对初始资金）；下方：每天收盘后的仓位占比。
 */
export function EquityChart({ rows, initialCash, height = 360 }: Props) {
  const box = useRef<HTMLDivElement | null>(null)
  const chartRef = useRef<IChartApi | null>(null)

  useEffect(() => {
    if (!box.current) return
    const chart = createChart(box.current, {
      autoSize: true,
      localization: { locale: "zh-CN", priceFormatter: asPct },
      layout: { textColor: "#4a5568", attributionLogo: true },
      grid: { vertLines: { visible: false }, horzLines: { color: "#eef0f3" } },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false },
    })
    const ret = (v: string) => (Number(v) / initialCash - 1) * 100

    const buyHold = chart.addSeries(LineSeries, {
      color: BUY_HOLD,
      lineWidth: 2,
      title: "买入持有",
      priceLineVisible: false,
    })
    buyHold.setData(
      rows
        .filter((r) => r.buy_hold_equity !== null)
        .map((r) => ({ time: r.date as Time, value: ret(r.buy_hold_equity as string) })),
    )
    const strategy = chart.addSeries(LineSeries, {
      color: STRATEGY,
      lineWidth: 2,
      title: "策略",
      priceLineVisible: false,
    })
    strategy.setData(rows.map((r) => ({ time: r.date as Time, value: ret(r.equity) })))

    const position = chart.addSeries(
      HistogramSeries,
      { color: POSITION, priceLineVisible: false, lastValueVisible: false },
      1,
    )
    position.setData(rows.map((r) => ({ time: r.date as Time, value: r.position_pct * 100 })))
    chart.panes()[1]?.setHeight(80)
    chart.timeScale().fitContent()
    chartRef.current = chart
    return () => {
      chart.remove()
      chartRef.current = null
    }
  }, [rows, initialCash])

  return <div ref={box} style={{ width: "100%", height }} />
}
