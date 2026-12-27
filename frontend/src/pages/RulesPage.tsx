import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Plus, X } from "lucide-react"
import { useEffect, useState } from "react"
import { Link, useSearchParams } from "react-router"

import { ApiError, api } from "@/api/client"
import { GroupEditor, ConditionList, IndicatorPicker } from "@/components/rules/ConditionEditor"
import { RuleContext } from "@/components/rules/RuleContext"
import { NumInput, ValueInput } from "@/components/rules/ValueInput"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import {
  type AddKind,
  type Cond,
  type Rule,
  type RuleParam,
  blankAdd,
  blankRule,
  fromDefinition,
  paramOf,
  toDefinition,
} from "@/lib/rule"
import { cn } from "@/lib/utils"

const BLANK_ENTRY: Cond = {
  indicator: "drawdown_from_high",
  params: {},
  op: ">=",
  value: 0.3,
}
const BLANK_EXIT: Cond = { indicator: "profit_pct", params: {}, op: ">=", value: 0.3 }
const BLANK_ENV: Cond = {
  indicator: "benchmark_above_sma",
  params: {},
  op: ">=",
  value: 1,
}
const BLANK_CRASH: Cond = {
  indicator: "drop_in_days",
  params: { days: 5 },
  op: "cross_above",
  value: 0.15,
}

const ADD_KINDS: { value: AddKind | "none"; label: string }[] = [
  { value: "none", label: "不加仓" },
  { value: "step", label: "比上一档买入价再跌一定幅度" },
  { value: "indicator_step", label: "某个指标比上一档下单时再低一定幅度" },
  { value: "conditions", label: "满足条件时" },
  { value: "schedule", label: "按周期定投" },
]

const SIZING: { value: Rule["sizing"]["kind"]; label: string; unit?: string; percent?: boolean }[] =
  [
    { value: "FUND_PLAN_TIER", label: "按资金计划分档" },
    { value: "TARGET_PERCENT", label: "买到总资产的一定比例", percent: true },
    { value: "INITIAL_PERCENT", label: "每次买初始资金的一定比例", percent: true },
    { value: "AMOUNT", label: "每次买固定金额", unit: "元 / 美元" },
    { value: "SHARES", label: "每次买固定股数", unit: "股" },
  ]

function Section({
  title,
  description,
  children,
}: {
  title: string
  description?: string
  children: React.ReactNode
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent className="flex flex-col gap-3">{children}</CardContent>
    </Card>
  )
}

function Row({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <span className="w-40 shrink-0 text-sm">{label}</span>
      {children}
      {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
    </div>
  )
}

function Toggle({
  checked,
  onChange,
  label,
}: {
  checked: boolean
  onChange: (v: boolean) => void
  label: string
}) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <Checkbox checked={checked} onCheckedChange={(v) => onChange(v === true)} />
      {label}
    </label>
  )
}

function ParamsEditor({
  params,
  onChange,
}: {
  params: Record<string, RuleParam>
  onChange: (p: Record<string, RuleParam>) => void
}) {
  const entries = Object.entries(params)
  function set(key: string, p: RuleParam) {
    onChange({ ...params, [key]: p })
  }
  function add() {
    let i = entries.length + 1
    while (`p${i}` in params) i++
    onChange({
      ...params,
      [`p${i}`]: { label: "新参数", type: "percent", default: 0.1, min: 0, max: 1 },
    })
  }
  return (
    <div className="flex flex-col gap-2">
      {entries.length > 0 && (
        <div className="grid grid-cols-[minmax(0,1fr)_88px_96px_96px_96px_32px] items-center gap-2 text-xs text-muted-foreground">
          <span>名称</span>
          <span>类型</span>
          <span>默认值</span>
          <span>最小</span>
          <span>最大</span>
          <span />
        </div>
      )}
      {entries.map(([key, p]) => {
        const percent = p.type === "percent"
        return (
          <div
            key={key}
            className="grid grid-cols-[minmax(0,1fr)_88px_96px_96px_96px_32px] items-center gap-2"
          >
            <Input
              className="h-8"
              value={p.label}
              onChange={(e) => set(key, { ...p, label: e.target.value })}
            />
            {p.type === "choice" ? (
              <span className="text-sm">选项</span>
            ) : (
              <Select
                value={p.type}
                onValueChange={(t) => set(key, { ...p, type: t as RuleParam["type"] })}
              >
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="percent">百分比</SelectItem>
                  <SelectItem value="int">整数</SelectItem>
                  <SelectItem value="float">小数</SelectItem>
                </SelectContent>
              </Select>
            )}
            {p.type === "choice" ? (
              <span className="text-sm">{String(p.default)}</span>
            ) : (
              <NumInput
                className="w-full"
                value={typeof p.default === "number" ? p.default : null}
                onChange={(v) => set(key, { ...p, default: v ?? 0 })}
                percent={percent}
              />
            )}
            <NumInput
              className="w-full"
              value={p.min}
              onChange={(v) => set(key, { ...p, min: v })}
              percent={percent}
              placeholder="不限"
            />
            <NumInput
              className="w-full"
              value={p.max}
              onChange={(v) => set(key, { ...p, max: v })}
              percent={percent}
              placeholder="不限"
            />
            <Button
              variant="ghost"
              size="icon"
              className="size-7"
              aria-label="删除参数"
              onClick={() => {
                const next = { ...params }
                delete next[key]
                onChange(next)
              }}
            >
              <X className="size-4" />
            </Button>
          </div>
        )
      })}
      <Button variant="outline" size="sm" className="self-start" onClick={add}>
        <Plus className="size-4" />
        添加参数
      </Button>
    </div>
  )
}

function AddEditor({ rule, set }: { rule: Rule; set: (r: Partial<Rule>) => void }) {
  const add = rule.add
  return (
    <>
      <Row label="加仓方式">
        <Select
          value={add?.rule ?? "none"}
          onValueChange={(v) =>
            set({
              add:
                v === "none"
                  ? null
                  : {
                      ...(add ?? blankAdd()),
                      rule: v as AddKind,
                      indicator:
                        v === "indicator_step"
                          ? (add?.indicator ?? { indicator: "pe_percentile", params: {} })
                          : (add?.indicator ?? null),
                    },
            })
          }
        >
          <SelectTrigger className="w-72">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {ADD_KINDS.map((k) => (
              <SelectItem key={k.value} value={k.value}>
                {k.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Row>
      {add && (add.rule === "step" || add.rule === "indicator_step") && (
        <>
          {add.rule === "indicator_step" && add.indicator && (
            <Row label="看哪个指标">
              <IndicatorPicker
                value={add.indicator}
                onChange={(indicator) => set({ add: { ...add, indicator } })}
              />
            </Row>
          )}
          <Row
            label={add.rule === "step" ? "每再跌多少加一档" : "指标每再低多少加一档"}
            hint={add.rule === "step" ? "相对上一档的买入价" : "相对上一档下单时的指标值"}
          >
            <ValueInput
              value={add.step}
              onChange={(step) => set({ add: { ...add, step } })}
              percent
            />
          </Row>
        </>
      )}
      {add?.rule === "conditions" && (
        <GroupEditor
          group={add.conditions}
          onChange={(conditions) => set({ add: { ...add, conditions } })}
          blank={BLANK_ENTRY}
        />
      )}
      {add?.rule === "schedule" && (
        <Row label="多久买一次" hint="每个周期的第一个交易日；建仓也按这个周期">
          <Select
            value={add.every}
            onValueChange={(every) =>
              set({ add: { ...add, every: every as "MONTH" | "WEEK" } })
            }
          >
            <SelectTrigger className="w-28">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="MONTH">每月</SelectItem>
              <SelectItem value="WEEK">每周</SelectItem>
            </SelectContent>
          </Select>
        </Row>
      )}
      {add && add.rule !== "schedule" && (
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-muted-foreground">
            另外满足以下任一时也加一档（用“上穿”保证同一次暴跌只加一档）
          </span>
          <ConditionList
            items={add.any_extra}
            onChange={(any_extra) => set({ add: { ...add, any_extra } })}
            blank={BLANK_CRASH}
          />
        </div>
      )}
    </>
  )
}

function ExitEditor({ rule, set }: { rule: Rule; set: (r: Partial<Rule>) => void }) {
  const steps = rule.exit
  function update(i: number, s: Rule["exit"][number]) {
    set({ exit: steps.map((x, j) => (j === i ? s : x)) })
  }
  return (
    <>
      {steps.length === 0 && (
        <p className="text-sm text-muted-foreground">没有分批卖出。回落止盈和止损也都不设时，这条规则只会买不会卖。</p>
      )}
      {steps.map((s, i) => (
        <div key={i} className="flex flex-col gap-3 rounded-lg border p-3">
          <div className="flex items-center gap-3">
            <span className="text-sm font-medium">第 {i + 1} 批</span>
            <span className="text-sm">卖出</span>
            <Select
              value={s.sell.kind}
              onValueChange={(kind) =>
                update(i, { ...s, sell: { kind: kind as typeof s.sell.kind, value: kind === "SHARES" ? 100 : 1 } })
              }
            >
              <SelectTrigger className="w-36">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="POSITION_PERCENT">当前持仓的</SelectItem>
                <SelectItem value="SHARES">固定股数</SelectItem>
              </SelectContent>
            </Select>
            <ValueInput
              value={s.sell.value}
              onChange={(value) => update(i, { ...s, sell: { ...s.sell, value: value ?? 0 } })}
              percent={s.sell.kind === "POSITION_PERCENT"}
            />
            <Button
              variant="ghost"
              size="sm"
              className="ml-auto text-muted-foreground"
              onClick={() => set({ exit: steps.filter((_, j) => j !== i) })}
            >
              删除这一批
            </Button>
          </div>
          <GroupEditor
            group={s.when}
            onChange={(when) => update(i, { ...s, when })}
            blank={BLANK_EXIT}
          />
        </div>
      ))}
      <Button
        variant="outline"
        size="sm"
        className="self-start"
        onClick={() =>
          set({
            exit: [
              ...steps,
              {
                when: { all: [structuredClone(BLANK_EXIT)], any: [] },
                sell: { kind: "POSITION_PERCENT", value: 1 },
              },
            ],
          })
        }
      >
        <Plus className="size-4" />
        添加一批卖出
      </Button>
    </>
  )
}

function FundPlanEditor({ rule, set }: { rule: Rule; set: (r: Partial<Rule>) => void }) {
  const sizing = SIZING.find((s) => s.value === rule.sizing.kind)
  const fp = rule.fund_plan
  const total =
    fp &&
    [...fp.tier_weights, fp.reserve_cash_pct].reduce<number | null>((acc, w) => {
      const v = typeof w === "number" ? w : rule.params[paramOf(w) ?? ""]?.default
      return acc === null || typeof v !== "number" ? null : acc + v
    }, 0)
  return (
    <>
      <Row label="每次买多少">
        <Select
          value={rule.sizing.kind}
          onValueChange={(kind) => {
            const k = kind as Rule["sizing"]["kind"]
            set({
              sizing: { kind: k, value: k === "FUND_PLAN_TIER" ? null : (rule.sizing.value ?? 1) },
              fund_plan:
                k === "FUND_PLAN_TIER"
                  ? (fp ?? {
                      tiers: 4,
                      tier_weights: [0.225, 0.225, 0.225, 0.225],
                      reserve_cash_pct: 0.1,
                      base_on: "EQUITY_AT_ROUND_START",
                    })
                  : fp,
            })
          }}
        >
          <SelectTrigger className="w-60">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {SIZING.map((s) => (
              <SelectItem key={s.value} value={s.value}>
                {s.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {rule.sizing.kind !== "FUND_PLAN_TIER" && (
          <ValueInput
            value={rule.sizing.value}
            onChange={(value) => set({ sizing: { ...rule.sizing, value } })}
            percent={sizing?.percent}
          />
        )}
        {sizing?.unit && <span className="text-sm text-muted-foreground">{sizing.unit}</span>}
      </Row>
      {rule.sizing.kind === "FUND_PLAN_TIER" && fp && (
        <>
          <Row label="分几档">
            <NumInput
              className="w-20"
              value={fp.tiers}
              onChange={(v) => {
                const tiers = Math.max(1, Math.min(10, Math.round(v ?? 1)))
                const last = fp.tier_weights.at(-1) ?? 0.25
                const tier_weights = Array.from({ length: tiers }, (_, i) => fp.tier_weights[i] ?? last)
                set({ fund_plan: { ...fp, tiers, tier_weights } })
              }}
            />
          </Row>
          <Row label="每档投入比例">
            <div className="flex flex-wrap gap-2">
              {fp.tier_weights.map((w, i) => (
                <ValueInput
                  key={i}
                  value={w}
                  onChange={(v) =>
                    set({
                      fund_plan: {
                        ...fp,
                        tier_weights: fp.tier_weights.map((x, j) => (j === i ? (v ?? 0) : x)),
                      },
                    })
                  }
                  percent
                  className="w-20"
                />
              ))}
            </div>
          </Row>
          <Row label="始终保留现金">
            <ValueInput
              value={fp.reserve_cash_pct}
              onChange={(v) => set({ fund_plan: { ...fp, reserve_cash_pct: v ?? 0 } })}
              percent
            />
          </Row>
          <Row label="比例按什么算">
            <Select
              value={fp.base_on}
              onValueChange={(base_on) =>
                set({ fund_plan: { ...fp, base_on: base_on as typeof fp.base_on } })
              }
            >
              <SelectTrigger className="w-56">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="EQUITY_AT_ROUND_START">这一轮开始时的总资产</SelectItem>
                <SelectItem value="INITIAL_CASH">初始资金</SelectItem>
              </SelectContent>
            </Select>
          </Row>
          {total !== null && (
            <p className={cn("text-sm", total > 1 + 1e-9 ? "text-destructive" : "text-muted-foreground")}>
              各档加保留现金合计 {Math.round(total * 1000) / 10}%
              {total > 1 + 1e-9 ? "，超过 100%，保存时会被拒绝" : ""}
            </p>
          )}
        </>
      )}
    </>
  )
}

function RuleForm({ rule, set }: { rule: Rule; set: (r: Partial<Rule>) => void }) {
  const t = rule.trailing_take_profit
  const sl = rule.stop_loss
  return (
    <div className="flex flex-col gap-4">
      <Section title="基本信息">
        <Row label="规则名称">
          <Input
            className="h-8 w-72"
            value={rule.name}
            maxLength={40}
            placeholder="例如：我的方法 第一批卖一半"
            onChange={(e) => set({ name: e.target.value })}
          />
        </Row>
        <Row label="适用市场" hint="用到市盈率分位时只能选 A 股">
          <Select
            value={rule.market_scope}
            onValueChange={(v) => set({ market_scope: v as Rule["market_scope"] })}
          >
            <SelectTrigger className="w-32">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">A 股和美股</SelectItem>
              <SelectItem value="CN">只用于 A 股</SelectItem>
              <SelectItem value="US">只用于美股</SelectItem>
            </SelectContent>
          </Select>
        </Row>
      </Section>

      <Section
        title="可调参数"
        description="条件里的数值可以改成引用参数，回测页上就能直接改这些参数，不用每次回到这里。"
      >
        <ParamsEditor params={rule.params} onChange={(params) => set({ params })} />
      </Section>

      <Section title="市场环境" description="全部满足才允许建仓；例如大盘在 200 日均线上方。">
        <ConditionList
          items={rule.environment}
          onChange={(environment) => set({ environment })}
          blank={BLANK_ENV}
          empty="不看大盘，只看个股。"
        />
      </Section>

      <Section title="建仓" description="空仓时满足这些条件就买第一档。">
        <GroupEditor
          group={rule.entry}
          onChange={(entry) => set({ entry })}
          blank={BLANK_ENTRY}
          empty="不填表示空仓时直接买入。"
        />
      </Section>

      <Section title="加仓" description="持仓后再买第二档起；每一档只触发一次。">
        <AddEditor rule={rule} set={set} />
      </Section>

      <Section
        title="分批卖出"
        description="按顺序各触发一次；前一批没卖时不看后面的。一轮卖空后重新计数。"
      >
        <ExitEditor rule={rule} set={set} />
      </Section>

      <Section title="回落止盈" description="盈利曾经超过一定幅度后，从最高盈利回落一定幅度就把剩下的全部卖出。">
        <Toggle
          checked={!!t}
          onChange={(on) =>
            set({ trailing_take_profit: on ? { activate_profit: 0.3, drawdown_from_peak: 0.15 } : null })
          }
          label="启用回落止盈"
        />
        {t && (
          <>
            <Row label="盈利超过多少后开始盯">
              <ValueInput
                value={t.activate_profit}
                onChange={(v) => set({ trailing_take_profit: { ...t, activate_profit: v ?? 0 } })}
                percent
              />
            </Row>
            <Row label="从最高盈利回落多少卖出" hint="按盈利的百分点算，最高赚 50%、回落 15 即赚 35% 时卖">
              <ValueInput
                value={t.drawdown_from_peak}
                onChange={(v) => set({ trailing_take_profit: { ...t, drawdown_from_peak: v ?? 0 } })}
                percent
              />
            </Row>
          </>
        )}
      </Section>

      <Section title="止损" description="每天收盘后挂止损单，触发价 = 平均成本 × (1 − 止损比例)。">
        <Toggle
          checked={!!sl}
          onChange={(on) => set({ stop_loss: on ? { value: 0.2 } : null })}
          label="启用止损"
        />
        {sl && (
          <Row label="亏损多少卖出全部">
            <ValueInput value={sl.value} onChange={(v) => set({ stop_loss: { value: v ?? 0 } })} percent />
          </Row>
        )}
      </Section>

      <Section title="底仓与再次建仓">
        <Row label="保留底仓比例" hint="卖出时持仓不低于本轮最大持仓 × 这个比例">
          <ValueInput
            value={rule.keep_base_position}
            onChange={(v) => set({ keep_base_position: v ?? 0 })}
            percent
          />
        </Row>
        <Toggle
          checked={rule.reentry}
          onChange={(reentry) => set({ reentry })}
          label="卖空后重新等待建仓条件，再开下一轮"
        />
      </Section>

      <Section title="下单方式">
        <Row label="订单类型">
          <Select
            value={rule.order.type}
            onValueChange={(type) =>
              set({ order: { ...rule.order, type: type as Rule["order"]["type"] } })
            }
          >
            <SelectTrigger className="w-56">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="MARKET_OPEN">次日开盘价成交</SelectItem>
              <SelectItem value="LIMIT">限价单</SelectItem>
            </SelectContent>
          </Select>
        </Row>
        {rule.order.type === "LIMIT" && (
          <>
            <Row label="限价偏移" hint="买入限价 = 信号日收盘价 × (1 + 偏移)，卖出 = × (1 − 偏移)">
              <ValueInput
                value={rule.order.limit_offset}
                onChange={(v) => set({ order: { ...rule.order, limit_offset: v ?? 0 } })}
                percent
              />
            </Row>
            <Row label="有效几个交易日">
              <NumInput
                className="w-20"
                value={typeof rule.order.valid_days === "number" ? rule.order.valid_days : 1}
                onChange={(v) => set({ order: { ...rule.order, valid_days: Math.max(1, Math.round(v ?? 1)) } })}
              />
            </Row>
          </>
        )}
      </Section>

      <Section title="仓位与资金计划" description="分档买入时，每档比例加保留现金不能超过 100%。">
        <FundPlanEditor rule={rule} set={set} />
      </Section>

      <Section title="说明" description="写给以后的自己看：这条规则怎么买卖、适合什么行情。">
        <div className="flex flex-col gap-1.5">
          <Label>规则</Label>
          <Textarea
            rows={3}
            value={rule.guide.rule}
            onChange={(e) => set({ guide: { ...rule.guide, rule: e.target.value } })}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label>适合的行情</Label>
          <Textarea
            rows={2}
            value={rule.guide.market_fit}
            onChange={(e) => set({ guide: { ...rule.guide, market_fit: e.target.value } })}
          />
        </div>
      </Section>
    </div>
  )
}

/** 规则表单：从模板复制、按部件修改、保存为自己的规则（US7） */
export function RulesPage() {
  const queryClient = useQueryClient()
  const [search, setSearch] = useSearchParams()
  const id = search.get("id")
  const from = search.get("from")

  const strategies = useQuery({ queryKey: ["strategies"], queryFn: api.strategies })
  const indicators = useQuery({ queryKey: ["indicators"], queryFn: api.indicators })
  const source = id ?? from
  const detail = useQuery({
    queryKey: ["strategy", source],
    queryFn: () => api.strategy(source as string),
    enabled: !!source,
  })

  const [rule, setRule] = useState<Rule>(blankRule)
  const [loadedFrom, setLoadedFrom] = useState<string | null>(null)
  const [confirm, setConfirm] = useState<string[] | null>(null)
  const [saved, setSaved] = useState<{ id: string; name: string } | null>(null)

  useEffect(() => {
    const key = `${id ?? ""}|${from ?? ""}`
    if (!source) {
      if (loadedFrom !== key) {
        setRule(blankRule())
        setLoadedFrom(key)
      }
      return
    }
    if (!detail.data || loadedFrom === key) return
    const r = fromDefinition(detail.data.definition)
    if (!id) {
      r.name = `${r.name}（副本）`
      r.guide = { ...r.guide, source: `复制自“${detail.data.definition.name as string}”` }
    }
    setRule(r)
    setLoadedFrom(key)
  }, [detail.data, id, from, source, loadedFrom])

  const set = (patch: Partial<Rule>) => {
    setRule((r) => ({ ...r, ...patch }))
    setSaved(null)
  }

  const save = useMutation({
    mutationFn: (confirmed: boolean) => api.saveStrategy(id, toDefinition(rule), confirmed),
    onSuccess: (s) => {
      setConfirm(null)
      setSaved({ id: s.id, name: s.name })
      queryClient.invalidateQueries({ queryKey: ["strategies"] })
      queryClient.invalidateQueries({ queryKey: ["strategy", s.id] })
      if (s.id !== id) setSearch({ id: s.id })
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === "NO_EXIT") {
        setConfirm((e.detail.warnings as string[]) ?? [e.message])
      }
    },
  })

  const remove = useMutation({
    mutationFn: () => api.deleteStrategy(id as string),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["strategies"] })
      setSearch({})
    },
  })

  const all = strategies.data ?? []
  const mine = all.filter((s) => s.origin === "USER")
  const copyable = all.filter((s) => s.origin !== "USER")
  const error = save.error instanceof ApiError && save.error.code !== "NO_EXIT" ? save.error : null

  return (
    <div className="mx-auto grid max-w-[1400px] gap-8 p-6 lg:grid-cols-[260px_minmax(0,1fr)]">
      <aside className="flex flex-col gap-5 lg:sticky lg:top-6 lg:self-start">
        <div className="flex flex-col gap-1.5">
          <Label>从模板或经典策略复制</Label>
          <Select value={from ?? ""} onValueChange={(v) => setSearch({ from: v })}>
            <SelectTrigger className="w-full">
              <SelectValue placeholder="选择一个开始改" />
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                <SelectLabel>我的方法模板</SelectLabel>
                {copyable
                  .filter((s) => s.origin === "TEMPLATE")
                  .map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.name}
                    </SelectItem>
                  ))}
              </SelectGroup>
              <SelectGroup>
                <SelectLabel>经典策略</SelectLabel>
                {copyable
                  .filter((s) => s.origin === "BUILTIN")
                  .map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.name}
                    </SelectItem>
                  ))}
              </SelectGroup>
            </SelectContent>
          </Select>
          <div className="flex items-center gap-3">
            <Button variant="outline" size="sm" onClick={() => setSearch({})}>
              从空白开始
            </Button>
            <Link
              className="text-xs underline underline-offset-2"
              to={source ? `/guide?id=${encodeURIComponent(source)}` : "/guide"}
            >
              {source ? "看这个策略的说明" : "看各策略的说明"}
            </Link>
          </div>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label>我的规则</Label>
          {mine.length === 0 && <p className="text-sm text-muted-foreground">还没有保存过规则。</p>}
          {mine.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => setSearch({ id: s.id })}
              className={cn(
                "rounded-md px-2.5 py-1.5 text-left text-sm hover:bg-muted",
                s.id === id && "bg-muted font-medium",
              )}
            >
              {s.name}
              <span className="ml-1.5 text-xs text-muted-foreground">第 {s.version} 版</span>
            </button>
          ))}
        </div>
      </aside>

      <main className="flex min-w-0 flex-col gap-4">
        <div>
          <h1 className="text-xl font-semibold">{id ? "修改规则" : "新建规则"}</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {id
              ? "保存后版本号加 1；之前跑过的回测仍按当时的规则保存，不受影响。"
              : from
                ? "改好后保存为自己的规则，模板本身不会被改动。"
                : "按部件一栏一栏填；也可以先在左边选一个模板复制再改。"}
          </p>
        </div>

        {source && detail.isLoading ? (
          <p className="text-sm text-muted-foreground">加载中…</p>
        ) : (
          <RuleContext.Provider
            value={{
              indicators: indicators.data ?? [],
              params: rule.params,
              market: rule.market_scope,
            }}
          >
            <RuleForm rule={rule} set={set} />
          </RuleContext.Provider>
        )}

        <div className="sticky bottom-0 -mx-1 flex flex-wrap items-center gap-3 border-t bg-background/95 px-1 py-3 backdrop-blur">
          <Button onClick={() => save.mutate(false)} disabled={save.isPending || !rule.name.trim()}>
            {save.isPending ? "保存中…" : id ? "保存修改" : "保存为我的规则"}
          </Button>
          {id && (
            <Button
              variant="outline"
              onClick={() => {
                if (window.confirm(`删除“${rule.name}”？之前跑过的回测记录会保留。`)) remove.mutate()
              }}
              disabled={remove.isPending}
            >
              删除
            </Button>
          )}
          {error && <span className="text-sm text-destructive">{error.message}</span>}
          {saved && saved.id === id && (
            <span className="text-sm text-muted-foreground">
              已保存“{saved.name}”。
              <Link className="ml-1 underline" to={`/backtest?strategy=${encodeURIComponent(id)}`}>
                去回测
              </Link>
            </span>
          )}
        </div>
      </main>

      <Dialog open={!!confirm} onOpenChange={(open) => !open && setConfirm(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>这条规则只会买不会卖</DialogTitle>
            <DialogDescription>
              {confirm?.join("；")}。买入后会一直拿到回测结束，适合单独看“买点”好不好；确定要这样保存吗？
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirm(null)}>
              回去加卖出
            </Button>
            <Button onClick={() => save.mutate(true)} disabled={save.isPending}>
              仍然保存
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
