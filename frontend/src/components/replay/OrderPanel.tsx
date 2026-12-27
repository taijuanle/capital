import { useEffect, useState } from "react"

import type { QuantityInput, ReplayOrderInput, ReplayState } from "@/api/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { money } from "@/lib/format"
import { cn } from "@/lib/utils"

type Side = ReplayOrderInput["side"]
type Kind = QuantityInput["kind"]

const KINDS: Record<Side, { kind: Kind; label: string; unit: string }[]> = {
  BUY: [
    { kind: "SHARES", label: "股数", unit: "股" },
    { kind: "AMOUNT", label: "金额", unit: "" },
    { kind: "TARGET_PERCENT", label: "买到总资产的", unit: "%" },
  ],
  SELL: [
    { kind: "SHARES", label: "股数", unit: "股" },
    { kind: "POSITION_PERCENT", label: "持仓的", unit: "%" },
  ],
}

function Toggle<T extends string>({
  value,
  options,
  onChange,
}: {
  value: T
  options: { value: T; label: string; tone?: string }[]
  onChange: (v: T) => void
}) {
  return (
    <div className="inline-flex rounded-md border p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          onClick={() => onChange(o.value)}
          className={cn(
            "rounded px-3 py-1 text-sm",
            value === o.value
              ? cn("bg-secondary font-medium", o.tone)
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

interface Props {
  state: ReplayState
  busy: boolean
  onSubmit: (order: ReplayOrderInput) => void
}

/** 手动下单：开盘价单或限价单，数量可按股数、金额、目标仓位或持仓比例填写 */
export function OrderPanel({ state, busy, onSubmit }: Props) {
  const acct = state.account
  const [side, setSide] = useState<Side>("BUY")
  const [type, setType] = useState<ReplayOrderInput["order_type"]>("MARKET_OPEN")
  const [kind, setKind] = useState<Kind>("SHARES")
  const [value, setValue] = useState("")
  const [limit, setLimit] = useState(acct.close)
  const [days, setDays] = useState("5")
  const [reason, setReason] = useState("")

  useEffect(() => {
    if (type === "MARKET_OPEN") setLimit(acct.close)
  }, [acct.close, type])

  function pickSide(s: Side) {
    setSide(s)
    if (!KINDS[s].some((k) => k.kind === kind)) setKind("SHARES")
  }

  const def = KINDS[side].find((k) => k.kind === kind)!
  const n = Number(value)
  const valid = value !== "" && n > 0 && (type === "MARKET_OPEN" || Number(limit) > 0)
  const close = Number(acct.close)
  const lot = state.lot_size

  let hint = ""
  if (side === "BUY") {
    const lots = Math.floor(Number(acct.cash) / (close * lot))
    hint = `一手 ${lot} 股，按今天收盘价一手约 ${money(close * lot)} ${state.currency}，现金约够 ${lots} 手`
  } else {
    hint = `持有 ${acct.quantity} 股，其中下一个交易日可卖 ${acct.sellable} 股`
  }

  function submit() {
    const v = def.unit === "%" ? String(n / 100) : value
    onSubmit({
      side,
      order_type: type,
      quantity: { kind, value: v },
      limit_price: type === "LIMIT" ? limit : undefined,
      valid_days: type === "LIMIT" ? Math.max(1, Number(days) || 1) : 1,
      reason: reason.trim() || undefined,
    })
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        <Toggle
          value={side}
          onChange={pickSide}
          options={[
            { value: "BUY", label: "买入", tone: "text-up" },
            { value: "SELL", label: "卖出", tone: "text-down" },
          ]}
        />
        <Toggle
          value={type}
          onChange={setType}
          options={[
            { value: "MARKET_OPEN", label: "开盘价" },
            { value: "LIMIT", label: "限价" },
          ]}
        />
      </div>

      <div className="flex flex-col gap-1.5">
        <Label>数量</Label>
        <div className="flex gap-2">
          <select
            className="h-9 rounded-md border bg-transparent px-2 text-sm"
            value={kind}
            onChange={(e) => setKind(e.target.value as Kind)}
          >
            {KINDS[side].map((k) => (
              <option key={k.kind} value={k.kind}>
                {k.label}
              </option>
            ))}
          </select>
          <Input
            type="number"
            inputMode="decimal"
            min={0}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder={def.unit === "%" ? "例如 50" : def.unit === "股" ? String(lot) : ""}
          />
          <span className="self-center text-sm text-muted-foreground">
            {def.unit || state.currency}
          </span>
        </div>
        <span className="text-xs text-muted-foreground">{hint}</span>
      </div>

      {type === "LIMIT" && (
        <div className="grid grid-cols-2 gap-2">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="limit">限价</Label>
            <Input
              id="limit"
              type="number"
              inputMode="decimal"
              value={limit}
              onChange={(e) => setLimit(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="days">有效天数</Label>
            <Input
              id="days"
              type="number"
              min={1}
              max={60}
              value={days}
              onChange={(e) => setDays(e.target.value)}
            />
          </div>
          <span className="col-span-2 text-xs text-muted-foreground">
            {side === "BUY" ? "最低价低于限价才成交" : "最高价高于限价才成交"}
            ，刚好碰到不算；开盘就越过限价时按开盘价成交
          </span>
        </div>
      )}

      <div className="flex flex-col gap-1.5">
        <Label htmlFor="reason">理由（可不填，会记在成交里）</Label>
        <Input id="reason" value={reason} onChange={(e) => setReason(e.target.value)} />
      </div>

      <Button onClick={submit} disabled={busy || !valid}>
        {side === "BUY" ? "下买单" : "下卖单"}，下一个交易日生效
      </Button>
    </div>
  )
}
