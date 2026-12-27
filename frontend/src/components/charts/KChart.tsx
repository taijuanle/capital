import { useEffect, useRef } from "react"
import {
  CandlestickSeries,
  HistogramSeries,
  createChart,
  createSeriesMarkers,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type Time,
} from "lightweight-charts"

import type { Bar, MarkerRow } from "@/api/client"

/** A 股习惯：红涨绿跌 */
const UP = "#e03131"
const DOWN = "#2f9e44"

function toCandle(b: Bar): CandlestickData<Time> {
  return {
    time: b.date as Time,
    open: Number(b.open),
    high: Number(b.high),
    low: Number(b.low),
    close: Number(b.close),
  }
}

function toVolume(b: Bar): HistogramData<Time> {
  const up = Number(b.close) >= Number(b.open)
  return {
    time: b.date as Time,
    value: b.volume,
    color: up ? "rgba(224,49,49,0.45)" : "rgba(47,158,68,0.45)",
  }
}

/** 同一天的多笔同向成交合并成一个标记 */
function toMarkers(rows: MarkerRow[]): SeriesMarker<Time>[] {
  const merged = new Map<string, { row: MarkerRow; quantity: number }>()
  for (const r of rows) {
    const key = `${r.date}-${r.side}`
    const prev = merged.get(key)
    if (prev) prev.quantity += r.quantity
    else merged.set(key, { row: r, quantity: r.quantity })
  }
  return [...merged.values()]
    .sort((a, b) => a.row.date.localeCompare(b.row.date))
    .map(({ row, quantity }) =>
      row.side === "BUY"
        ? {
            time: row.date as Time,
            position: "belowBar",
            shape: "arrowUp",
            color: UP,
            text: `买 ${quantity}`,
          }
        : {
            time: row.date as Time,
            position: "aboveBar",
            shape: "arrowDown",
            color: DOWN,
            text: `卖 ${quantity}`,
          },
    )
}

interface Props {
  bars: Bar[]
  markers?: MarkerRow[]
  height?: number
}

/**
 * K 线与成交量，可叠加买卖标记。bars 只在末尾追加一根时用 update，不重置视图；其他变化整体重画。
 */
export function KChart({ bars, markers, height = 420 }: Props) {
  const box = useRef<HTMLDivElement | null>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null)
  const volRef = useRef<ISeriesApi<"Histogram"> | null>(null)
  const markersRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null)
  const shown = useRef<Bar[]>([])

  useEffect(() => {
    if (!box.current) return
    const chart = createChart(box.current, {
      autoSize: true,
      localization: { locale: "zh-CN" },
      timeScale: { rightOffset: 4 },
    })
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: UP,
      downColor: DOWN,
      borderUpColor: UP,
      borderDownColor: DOWN,
      wickUpColor: UP,
      wickDownColor: DOWN,
    })
    const volume = chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" } }, 1)
    chart.panes()[1]?.setHeight(90)
    chartRef.current = chart
    candleRef.current = candles
    volRef.current = volume
    markersRef.current = createSeriesMarkers(candles, [])
    return () => {
      chart.remove()
      chartRef.current = null
      candleRef.current = null
      volRef.current = null
      markersRef.current = null
      shown.current = []
    }
  }, [])

  useEffect(() => {
    const candles = candleRef.current
    const volume = volRef.current
    if (!candles || !volume) return
    const prev = shown.current
    const appendedOne =
      prev.length > 0 &&
      bars.length === prev.length + 1 &&
      bars[prev.length - 1]?.date === prev[prev.length - 1].date
    if (appendedOne) {
      const last = bars[bars.length - 1]
      candles.update(toCandle(last))
      volume.update(toVolume(last))
    } else {
      candles.setData(bars.map(toCandle))
      volume.setData(bars.map(toVolume))
      chartRef.current?.timeScale().fitContent()
    }
    shown.current = bars
  }, [bars])

  useEffect(() => {
    markersRef.current?.setMarkers(markers ? toMarkers(markers) : [])
  }, [markers, bars])

  return <div ref={box} style={{ width: "100%", height }} />
}
