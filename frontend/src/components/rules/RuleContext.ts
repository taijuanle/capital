import { createContext, useContext } from "react"

import type { Indicator } from "@/api/client"
import type { RuleParam } from "@/lib/rule"

export interface RuleCtx {
  indicators: Indicator[]
  params: Record<string, RuleParam>
  market: "ALL" | "CN" | "US"
}

export const RuleContext = createContext<RuleCtx>({ indicators: [], params: {}, market: "ALL" })

export function useRule() {
  return useContext(RuleContext)
}
