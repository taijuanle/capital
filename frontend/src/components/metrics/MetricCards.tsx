import type { Metric } from "@/api/client"
import { metricValue, toneOf } from "@/lib/format"
import { cn } from "@/lib/utils"

interface Props {
  strategy: Metric[]
  buyHold: Metric[]
  /** 第一栏的名称，重放时为“我的操作” */
  label?: string
}

const SIGNED = new Set(["total_return", "cagr", "vs_buy_hold"])

/**
 * 策略与买入持有逐项对照。资金曲线类指标两边都有；交易类指标只属于策略，买入持有一栏留空。
 */
export function MetricCards({ strategy, buyHold, label = "策略" }: Props) {
  const bh = new Map(buyHold.map((m) => [m.key, m]))
  return (
    <table className="w-full border-collapse text-sm">
      <thead>
        <tr className="border-b text-left text-muted-foreground">
          <th className="py-2 pr-4 font-normal">指标</th>
          <th className="py-2 pr-4 text-right font-normal">
            <span className="mr-1.5 inline-block size-2 rounded-full bg-strategy" />
            {label}
          </th>
          <th className="py-2 pr-4 text-right font-normal">
            <span className="mr-1.5 inline-block size-2 rounded-full bg-buyhold" />
            买入持有
          </th>
          <th className="py-2 font-normal">怎么理解</th>
        </tr>
      </thead>
      <tbody>
        {strategy.map((m) => {
          const other = bh.get(m.key)
          const tone = SIGNED.has(m.key) && typeof m.value === "number" ? toneOf(m.value) : ""
          const otherTone =
            SIGNED.has(m.key) && typeof other?.value === "number" ? toneOf(other.value) : ""
          return (
            <tr key={m.key} className="border-b border-border/60 align-top last:border-0">
              <td className="py-2.5 pr-4 whitespace-nowrap">{m.label}</td>
              <td className={cn("num py-2.5 pr-4 text-right font-medium whitespace-nowrap", tone)}>
                {metricValue(m)}
              </td>
              <td
                className={cn(
                  "num py-2.5 pr-4 text-right whitespace-nowrap text-muted-foreground",
                  otherTone,
                )}
              >
                {other ? metricValue(other) : ""}
              </td>
              <td className="py-2.5 leading-relaxed text-muted-foreground">{m.explanation}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
