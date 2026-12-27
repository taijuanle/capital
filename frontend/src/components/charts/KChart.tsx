import { useEffect, useRef } from "react"
import {
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  createChart,
  createSeriesMarkers,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type LineData,
  type SeriesMarker,
  type Time,
  type WhitespaceData,
} from "lightweight-charts"

import type { Bar, MarkerRow } from "@/api/client"

/** A 股习惯：红涨绿跌 */
const UP = "#e03131"
const DOWN = "#2f9e44"
const MA_COLORS = ["#d9822b", "#3b6fd4", "#8a5cc7"]

function toCandle(b: Bar): CandlestickData<Time> {
  return {
    time: b.date as Time,
    open: Number(b.open),
    high: Number(b.high),
    low: Number(b.low),
    close: Number(b.close),
  }
}

function toVolume(b: Bar): HistogramData<Time> | WhitespaceData<Time> {
  if (b.volume === null) return { time: b.date as Time }
  const up = Number(b.close) >= Number(b.open)
  return {
    time: b.date as Time,
    value: b.volume,
    color: up ? "rgba(224,49,49,0.45)" : "rgba(47,158,68,0.45)",
  }
}

/** n 日均线：第 i 天只用第 i 天及以前的收盘价 */
function movingAverage(bars: Bar[], n: number): LineData<Time>[] {
  const out: LineData<Time>[] = []
  let sum = 0
  for (let i = 0; i < bars.length; i++) {
    sum += Number(bars[i].close)
    if (i >= n) sum -= Number(bars[i - n].close)
    if (i >= n - 1) out.push({ time: bars[i].date as Time, value: sum / n })
  }
  return out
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

/** 图表内部的时间统一换成 YYYY-MM-DD */
export function isoOf(time: Time): string {
  if (typeof time === "string") return time
  if (typeof time === "number") return new Date(time * 1000).toISOString().slice(0, 10)
  const mm = String(time.month).padStart(2, "0")
  const dd = String(time.day).padStart(2, "0")
  return `${time.year}-${mm}-${dd}`
}

interface Props {
  bars: Bar[]
  markers?: MarkerRow[]
  height?: number
  /** 均线周期，例如 [20, 60] */
  ma?: number[]
  /** 时间轴和十字线上的日期文字；盲测时换成“第 N 天” */
  timeLabel?: (iso: string) => string
}

/**
 * K 线与成交量，可叠加买卖标记和均线。bars 只在末尾追加一根时用 update，不重置视图；其他变化整体重画。
 */
export function KChart({ bars, markers, height = 420, ma = [], timeLabel }: Props) {
  const box = useRef<HTMLDivElement | null>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null)
  const volRef = useRef<ISeriesApi<"Histogram"> | null>(null)
  const maRef = useRef<ISeriesApi<"Line">[]>([])
  const markersRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null)
  const shown = useRef<Bar[]>([])
  const labelRef = useRef(timeLabel)
  labelRef.current = timeLabel
  const maKey = ma.join(",")

  useEffect(() => {
    if (!box.current) return
    const label = (t: Time) => (labelRef.current ? labelRef.current(isoOf(t)) : isoOf(t))
    const chart = createChart(box.current, {
      autoSize: true,
      localization: { locale: "zh-CN", timeFormatter: label },
      timeScale: {
        rightOffset: 4,
        tickMarkFormatter: (t: Time) => (labelRef.current ? labelRef.current(isoOf(t)) : null),
      },
    })
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: UP,
      downColor: DOWN,
      borderUpColor: UP,
      borderDownColor: DOWN,
      wickUpColor: UP,
      wickDownColor: DOWN,
    })
    maRef.current = ma.map((_, i) =>
      chart.addSeries(LineSeries, {
        color: MA_COLORS[i % MA_COLORS.length],
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      }),
    )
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
      maRef.current = []
      markersRef.current = null
      shown.current = []
    }
  }, [maKey])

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
      ma.forEach((n, i) => {
        if (bars.length < n) return
        const tail = movingAverage(bars.slice(-n), n)
        maRef.current[i]?.update(tail[tail.length - 1])
      })
    } else {
      candles.setData(bars.map(toCandle))
      volume.setData(bars.map(toVolume))
      ma.forEach((n, i) => maRef.current[i]?.setData(movingAverage(bars, n)))
      chartRef.current?.timeScale().fitContent()
    }
    shown.current = bars
  }, [bars, maKey])

  useEffect(() => {
    markersRef.current?.setMarkers(markers ? toMarkers(markers) : [])
  }, [markers, bars])

  return (
    <div className="flex flex-col gap-1">
      {ma.length > 0 && (
        <div className="flex gap-4 text-xs text-muted-foreground">
          {ma.map((n, i) => (
            <span key={n} className="flex items-center gap-1.5">
              <span
                className="inline-block h-0.5 w-4"
                style={{ background: MA_COLORS[i % MA_COLORS.length] }}
              />
              {n} 日均线
            </span>
          ))}
        </div>
      )}
      <div ref={box} style={{ width: "100%", height }} />
    </div>
  )
}
