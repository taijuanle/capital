import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { Suspense, lazy } from "react"
import { BrowserRouter, NavLink, Navigate, Route, Routes } from "react-router"

import { ErrorBoundary } from "@/components/ErrorBoundary"
import { cn } from "@/lib/utils"

const BacktestPage = lazy(() => import("@/pages/BacktestPage").then((m) => ({ default: m.BacktestPage })))
const ComparePage = lazy(() => import("@/pages/ComparePage").then((m) => ({ default: m.ComparePage })))
const DataPage = lazy(() => import("@/pages/DataPage").then((m) => ({ default: m.DataPage })))
const GuidePage = lazy(() => import("@/pages/GuidePage").then((m) => ({ default: m.GuidePage })))
const RulesPage = lazy(() => import("@/pages/RulesPage").then((m) => ({ default: m.RulesPage })))
const ReplayPage = lazy(() => import("@/pages/ReplayPage").then((m) => ({ default: m.ReplayPage })))
const Step0Page = lazy(() => import("@/pages/Step0Page").then((m) => ({ default: m.Step0Page })))

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
})

const NAV = [
  { to: "/backtest", label: "回测" },
  { to: "/compare", label: "策略对比" },
  { to: "/replay", label: "历史重放" },
  { to: "/rules", label: "我的规则" },
  { to: "/guide", label: "策略说明" },
  { to: "/data", label: "数据" },
]

function Nav() {
  return (
    <header className="border-b bg-card">
      <nav className="mx-auto flex max-w-[1400px] items-center gap-6 px-6">
        <span className="py-3 font-semibold">本地回测</span>
        {NAV.map((n) => (
          <NavLink
            key={n.to}
            to={n.to}
            className={({ isActive }) =>
              cn(
                "-mb-px border-b-2 py-3 text-sm",
                isActive
                  ? "border-strategy text-foreground"
                  : "border-transparent text-muted-foreground hover:text-foreground",
              )
            }
          >
            {n.label}
          </NavLink>
        ))}
      </nav>
    </header>
  )
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Nav />
        <ErrorBoundary>
          <Suspense
            fallback={<p className="px-6 py-10 text-sm text-muted-foreground">页面加载中…</p>}
          >
            <Routes>
              <Route path="/backtest" element={<BacktestPage />} />
              <Route path="/replay" element={<ReplayPage />} />
              <Route path="/compare" element={<ComparePage />} />
              <Route path="/rules" element={<RulesPage />} />
              <Route path="/guide" element={<GuidePage />} />
              <Route path="/data" element={<DataPage />} />
              <Route path="/step0" element={<Step0Page />} />
              <Route path="*" element={<Navigate to="/backtest" replace />} />
            </Routes>
          </Suspense>
        </ErrorBoundary>
      </BrowserRouter>
    </QueryClientProvider>
  )
}

export default App
