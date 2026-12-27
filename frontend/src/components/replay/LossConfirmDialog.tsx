import type { HorizonStats, LossReference } from "@/api/client"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { pct, signedPct, toneOf } from "@/lib/format"

function Stats({ title, s }: { title: string; s: HorizonStats }) {
  return (
    <div className="rounded-md border p-3">
      <div className="mb-2 text-sm font-medium">{title}</div>
      {s.count === 0 ? (
        <p className="text-sm text-muted-foreground">还看不到结果</p>
      ) : (
        <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm">
          <dt className="text-muted-foreground">样本</dt>
          <dd className="num text-right">{s.count} 次</dd>
          <dt className="text-muted-foreground">上涨的比例</dt>
          <dd className="num text-right">{pct(s.up_share, 0)}</dd>
          <dt className="text-muted-foreground">中位数</dt>
          <dd className={`num text-right ${toneOf(s.median)}`}>{signedPct(s.median, 1)}</dd>
          <dt className="text-muted-foreground">最好</dt>
          <dd className={`num text-right ${toneOf(s.best)}`}>{signedPct(s.best, 1)}</dd>
          <dt className="text-muted-foreground">最差</dt>
          <dd className={`num text-right ${toneOf(s.worst)}`}>{signedPct(s.worst, 1)}</dd>
        </dl>
      )}
    </div>
  )
}

interface Props {
  reference: LossReference | null
  busy: boolean
  dayLabel: (d: { t: number; date: string | null }) => string
  onConfirm: () => void
  onCancel: () => void
}

/** 亏损卖出前的确认：先看这只股票过去同等下跌之后怎样，只用今天以前的数据 */
export function LossConfirmDialog({ reference: ref, busy, dayLabel, onConfirm, onCancel }: Props) {
  return (
    <Dialog open={!!ref} onOpenChange={(open) => !open && onCancel()}>
      <DialogContent className="sm:max-w-xl">
        {ref && (
          <>
            <DialogHeader>
              <DialogTitle>这笔卖出会亏损，先看看历史</DialogTitle>
              <DialogDescription>
                现在离一年内最高收盘价跌了 {pct(ref.current_drawdown, 1)}。下面是这只股票过去从一年内高点跌到
                {pct(ref.level, 0)} 以上之后的表现，只用到
                {ref.data_until ? ` ${dayLabel(ref.data_until)} ` : "今天以前"}
                为止的数据。
              </DialogDescription>
            </DialogHeader>
            <p className="text-sm leading-relaxed">{ref.explanation}</p>
            <div className="grid grid-cols-2 gap-3">
              <Stats title="之后 120 个交易日（约半年）" s={ref.after_120d} />
              <Stats title="之后 250 个交易日（约一年）" s={ref.after_250d} />
            </div>
            {ref.episodes.length > 0 && (
              <div className="max-h-40 overflow-auto text-xs">
                <table className="w-full">
                  <thead className="text-muted-foreground">
                    <tr>
                      <th className="py-1 text-left font-normal">哪一次</th>
                      <th className="text-right font-normal">当时跌幅</th>
                      <th className="text-right font-normal">半年后</th>
                      <th className="text-right font-normal">一年后</th>
                    </tr>
                  </thead>
                  <tbody className="num">
                    {ref.episodes.map((e) => (
                      <tr key={e.t}>
                        <td className="py-0.5">{dayLabel(e)}</td>
                        <td className="text-right">{pct(e.drawdown, 1)}</td>
                        <td className={`text-right ${toneOf(e.after_120d)}`}>
                          {signedPct(e.after_120d, 1)}
                        </td>
                        <td className={`text-right ${toneOf(e.after_250d)}`}>
                          {signedPct(e.after_250d, 1)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <DialogFooter>
              <Button variant="outline" onClick={onCancel} disabled={busy}>
                再想想
              </Button>
              <Button variant="destructive" onClick={onConfirm} disabled={busy}>
                仍然卖出
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}
