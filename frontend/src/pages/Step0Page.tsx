import { useQuery } from "@tanstack/react-query"
import { useState } from "react"

import { api, type Bar } from "@/api/client"
import { KChart } from "@/components/charts/KChart"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

const LOOKBACK = 120

/**
 * 第 0 步技术验证：选一只股票和日期，看到当天为止的 K 线，按“下一天”逐日推进。
 * 只显示不复权价格，即当时盘面上的真实价格，不会因之后的分红送股而变。
 */
export function Step0Page() {
  const stocks = useQuery({ queryKey: ["stocks"], queryFn: api.stocks })
  const [symbol, setSymbol] = useState("600519.SH")
  const [start, setStart] = useState("2024-01-02")
  const [bars, setBars] = useState<Bar[]>([])
  const [atEnd, setAtEnd] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const available = (stocks.data ?? []).filter((s) => s.status !== "UNAVAILABLE")
  const current = bars[bars.length - 1]

  async function load() {
    setBusy(true)
    setError(null)
    try {
      const rows = await api.bars(symbol, { end: start, limit: LOOKBACK })
      setBars(rows)
      setAtEnd(false)
      if (rows.length === 0) setError("所选日期之前没有行情数据，请选更晚的日期")
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  async function nextDay() {
    if (!current) return
    setBusy(true)
    setError(null)
    try {
      const rows = await api.bars(symbol, { after: current.date, limit: 1 })
      if (rows.length === 0) setAtEnd(true)
      else setBars((prev) => [...prev, rows[0]])
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4 p-6">
      <h1 className="text-xl font-semibold">第 0 步：逐日看 K 线</h1>

      <Card>
        <CardContent className="flex flex-wrap items-end gap-4">
          <div className="flex flex-col gap-1.5">
            <Label>股票</Label>
            <Select value={symbol} onValueChange={setSymbol}>
              <SelectTrigger className="w-56">
                <SelectValue placeholder={stocks.isLoading ? "加载中…" : "选择股票"} />
              </SelectTrigger>
              <SelectContent>
                {available.map((s) => (
                  <SelectItem key={s.symbol} value={s.symbol}>
                    {s.name}（{s.symbol}）
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="start">从哪天开始</Label>
            <Input
              id="start"
              type="date"
              className="w-44"
              value={start}
              onChange={(e) => setStart(e.target.value)}
            />
          </div>
          <Button onClick={load} disabled={busy || !symbol || !start}>
            载入
          </Button>
          <Button variant="secondary" onClick={nextDay} disabled={busy || !current || atEnd}>
            下一天
          </Button>
          {stocks.isError && (
            <span className="text-sm text-destructive">无法连接后台服务，请先启动接口</span>
          )}
        </CardContent>
      </Card>

      {error && <p className="text-sm text-destructive">{error}</p>}

      {current && (
        <Card>
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-3 text-base">
              <span>{current.date}</span>
              <span className="font-normal text-muted-foreground">
                开 {current.open}　高 {current.high}　低 {current.low}　收 {current.close}
              </span>
              {current.trade_status !== "TRADING" && <Badge variant="outline">停牌</Badge>}
              {atEnd && <Badge variant="secondary">已到本地数据的最后一天</Badge>}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <KChart bars={bars} />
          </CardContent>
        </Card>
      )}
    </div>
  )
}
