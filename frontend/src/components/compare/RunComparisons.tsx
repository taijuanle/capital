import { useMutation } from "@tanstack/react-query"

import { api, type CompareRequest, type CompareResult, type Run } from "@/api/client"
import { Button } from "@/components/ui/button"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"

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
  }
}

function Section({
  intro,
  action,
  mutation,
}: {
  intro: string
  action: string
  mutation: ReturnType<typeof useMutation<CompareResult, Error, void>>
}) {
  return (
    <div className="flex flex-col gap-4 pt-3">
      <div className="flex flex-wrap items-center gap-4">
        <p className="max-w-2xl text-sm text-muted-foreground">{intro}</p>
        <Button variant="outline" onClick={() => mutation.mutate()} disabled={mutation.isPending}>
          {mutation.isPending ? "正在逐个回测…" : mutation.data ? "重新对比" : action}
        </Button>
      </div>
      {mutation.isError && <p className="text-sm text-destructive">{mutation.error.message}</p>}
      {mutation.data && <CompareTable data={mutation.data} />}
    </div>
  )
}

/** 回测结果下方的两种对比：同样的买入换卖出规则；同一个策略换资金档数 */
export function RunComparisons({ run, hasFundPlan }: { run: Run; hasFundPlan: boolean }) {
  const exits = useMutation<CompareResult, Error, void>({
    mutationFn: () => api.compareExits(requestOf(run)),
  })
  const tiers = useMutation<CompareResult, Error, void>({
    mutationFn: () => api.compareTiers({ ...requestOf(run), tiers: [1, 3, 5] }),
  })
  return (
    <Tabs defaultValue="exits">
      <TabsList>
        <TabsTrigger value="exits">卖出规则对比</TabsTrigger>
        <TabsTrigger value="tiers">资金分档对比</TabsTrigger>
      </TabsList>
      <TabsContent value="exits">
        <Section
          intro="买入完全不变，只换卖出规则：涨 10% 卖、涨 30% 卖、分批卖、回落止盈、估值高位卖、一直不卖。用来回答“我是不是卖早了”。"
          action="开始对比卖出规则"
          mutation={exits}
        />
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
    </Tabs>
  )
}
