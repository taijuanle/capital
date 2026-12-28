import { useState, type ReactNode } from "react"
import { useMutation, useQuery } from "@tanstack/react-query"

import {
  api,
  type CompareRequest,
  type CompareResult,
  type ParamDef,
  type Run,
  type Stock,
} from "@/api/client"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { RobustnessPanel } from "@/components/robustness/RobustnessPanel"

import { CompareTable } from "./CompareTable"

function requestOf(run: Run): CompareRequest {
  const q = run.request
  return {
    symbol: q.symbol,
    base_strategy_id: q.strategy_id,
    start: q.start ?? undefined,
    end: q.end ?? undefined,
    params: q.params,
    initial_cash: q.initial_cash ?? undefined,
    fees: q.fees,
  }
}

function Section({
  intro,
  action,
  mutation,
  disabled,
  children,
}: {
  intro: string
  action: string
  mutation: ReturnType<typeof useMutation<CompareResult, Error, void>>
  disabled?: boolean
  children?: ReactNode
}) {
  return (
    <div className="flex flex-col gap-4 pt-3">
      <p className="max-w-2xl text-sm text-muted-foreground">{intro}</p>
      {children}
      <div>
        <Button
          variant="outline"
          onClick={() => mutation.mutate()}
          disabled={mutation.isPending || disabled}
        >
          {mutation.isPending ? "正在逐个回测…" : mutation.data ? "重新对比" : action}
        </Button>
      </div>
      {mutation.isError && <p className="text-sm text-destructive">{mutation.error.message}</p>}
      {mutation.data && <CompareTable data={mutation.data} />}
    </div>
  )
}

/** 回测结果下方的对比：同样的买入换卖出规则；同一个策略换资金档数；参数网格 */
export function RunComparisons({
  run,
  stock,
  hasFundPlan,
  paramDefs,
}: {
  run: Run
  stock: Stock | undefined
  hasFundPlan: boolean
  paramDefs: Record<string, ParamDef> | undefined
}) {
  const variants = useQuery({ queryKey: ["exit-variants"], queryFn: api.exitVariants })
  const hasValuation = stock?.has_valuation ?? false
  const usable = (variants.data ?? []).filter((v) => hasValuation || !v.needs_valuation)
  const hidden = (variants.data ?? []).filter((v) => !usable.includes(v))
  const [unchecked, setUnchecked] = useState<Set<string>>(new Set())
  const chosen = usable.filter((v) => !unchecked.has(v.id)).map((v) => v.id)

  function toggle(id: string, on: boolean) {
    setUnchecked((prev) => {
      const next = new Set(prev)
      if (on) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const exits = useMutation<CompareResult, Error, void>({
    mutationFn: () => api.compareExits({ ...requestOf(run), exit_variants: chosen }),
  })
  const tiers = useMutation<CompareResult, Error, void>({
    mutationFn: () => api.compareTiers({ ...requestOf(run), tiers: [1, 3, 5] }),
  })
  return (
    <Tabs defaultValue="exits">
      <TabsList>
        <TabsTrigger value="exits">卖出规则对比</TabsTrigger>
        <TabsTrigger value="tiers">资金分档对比</TabsTrigger>
        <TabsTrigger value="grid">参数稳健性</TabsTrigger>
      </TabsList>
      <TabsContent value="exits">
        <Section
          intro="买入完全不变，只换卖出规则，用来回答“我是不是卖早了”。勾选想比的卖法，至少选一种。"
          action="开始对比卖出规则"
          mutation={exits}
          disabled={chosen.length === 0}
        >
          {variants.isError ? (
            <p className="text-sm text-destructive">卖出规则列表读取失败：{variants.error.message}</p>
          ) : (
            <div className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
              {usable.map((v) => (
                <label key={v.id} className="flex items-center gap-2 text-sm">
                  <Checkbox
                    checked={!unchecked.has(v.id)}
                    onCheckedChange={(c) => toggle(v.id, c === true)}
                  />
                  {v.label}
                </label>
              ))}
            </div>
          )}
          {stock && hidden.length > 0 && (
            <p className="text-xs text-muted-foreground">
              {hidden.map((v) => `“${v.label.split("：")[0]}”`).join("、")}需要市盈率数据，
              {stock.valuation_note
                ? `${stock.name}没有：${stock.valuation_note}。`
                : `本地还没有${stock.name}的估值数据，可以先在数据页更新。`}
            </p>
          )}
        </Section>
      </TabsContent>
      <TabsContent value="tiers">
        {hasFundPlan ? (
          <Section
            intro="同一个策略，资金分别一次买满、分 3 档、分 5 档，每档等额，保留现金比例不变。用来回答“分批到底值不值”。"
            action="开始对比分档"
            mutation={tiers}
          />
        ) : (
          <p className="pt-3 text-sm text-muted-foreground">
            这个策略不是按资金计划分档买入的，不能做分档对比；可以换成“我的方法（组合）”或“低位分批建仓”再试。
          </p>
        )}
      </TabsContent>
      <TabsContent value="grid">
        {paramDefs ? (
          <RobustnessPanel run={run} defs={paramDefs} />
        ) : (
          <p className="pt-3 text-sm text-muted-foreground">读取策略参数中…</p>
        )}
      </TabsContent>
    </Tabs>
  )
}
