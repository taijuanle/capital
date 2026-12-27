import { useState } from "react"

import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { type Num, paramOf, refTo } from "@/lib/rule"
import { cn } from "@/lib/utils"

import { useRule } from "./RuleContext"

/** 百分比按 30 显示、按 0.3 保存；避免 0.1 × 100 这类浮点误差显示出来 */
function show(v: number, percent: boolean) {
  return String(percent ? Math.round(v * 1e8) / 1e6 : v)
}

interface NumProps {
  value: number | null
  onChange: (v: number | null) => void
  percent?: boolean
  className?: string
  placeholder?: string
}

/** 自己保留输入中的文字，输入“0.”这类半截数字时不被外部值冲掉 */
export function NumInput({ value, onChange, percent = false, className, placeholder }: NumProps) {
  const [text, setText] = useState(value === null ? "" : show(value, percent))
  const [prev, setPrev] = useState({ value, percent })
  if (prev.value !== value || prev.percent !== percent) {
    setPrev({ value, percent })
    const parsed = text === "" ? null : Number(text) / (percent ? 100 : 1)
    if (parsed !== value || prev.percent !== percent) {
      setText(value === null ? "" : show(value, percent))
    }
  }
  return (
    <div className={cn("relative", className ?? "w-24")}>
      <Input
        inputMode="decimal"
        className={cn("num h-8 text-right", percent && "pr-6")}
        value={text}
        placeholder={placeholder}
        onChange={(e) => {
          const t = e.target.value.trim()
          setText(t)
          if (t === "") onChange(null)
          else if (Number.isFinite(Number(t))) onChange(Number(t) / (percent ? 100 : 1))
        }}
      />
      {percent && (
        <span className="pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 text-xs text-muted-foreground">
          %
        </span>
      )}
    </div>
  )
}

const FIXED = "__fixed"

interface ValueProps {
  value: Num | null
  onChange: (v: Num | null) => void
  percent?: boolean
  className?: string
  placeholder?: string
}

/** 固定数值，或者引用一个可调参数（回测页上可以改参数值） */
export function ValueInput({ value, onChange, percent = false, className, placeholder }: ValueProps) {
  const { params } = useRule()
  const ref = paramOf(value)
  const names = Object.keys(params).filter((k) => params[k].type !== "choice")
  const fixed = typeof value === "number" ? value : null
  return (
    <div className="flex items-center gap-1">
      {names.length > 0 && (
        <Select
          value={ref ?? FIXED}
          onValueChange={(v) => {
            if (v === FIXED) {
              const d = ref ? params[ref]?.default : null
              onChange(typeof d === "number" ? d : null)
            } else onChange(refTo(v))
          }}
        >
          <SelectTrigger className="max-w-40 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={FIXED}>填数值</SelectItem>
            {names.map((k) => (
              <SelectItem key={k} value={k}>
                参数：{params[k].label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}
      {ref ? (
        <span className="num text-xs whitespace-nowrap text-muted-foreground">
          默认{" "}
          {typeof params[ref]?.default === "number"
            ? show(params[ref].default as number, params[ref].type === "percent")
            : "—"}
          {params[ref]?.type === "percent" ? "%" : ""}
        </span>
      ) : (
        <NumInput
          value={fixed}
          onChange={onChange}
          percent={percent}
          className={className}
          placeholder={placeholder}
        />
      )}
    </div>
  )
}
