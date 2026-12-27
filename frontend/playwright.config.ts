import os from "node:os"
import path from "node:path"

import { defineConfig } from "@playwright/test"

/**
 * 页面流程测试：先构建页面，再单独起一个后端（端口 8010）提供页面和接口。
 * 行情读本机 data/clean；运行记录和规则写进临时数据库，不碰本机的数据库，开发服务器开着也能跑。
 */
const PORT = 8010
const DB = path.join(os.tmpdir(), `capital-e2e-${Date.now()}.duckdb`)

export default defineConfig({
  testDir: "tests/e2e",
  timeout: 60_000,
  workers: 1,
  reporter: [["list"]],
  use: {
    // 用 Windows 自带的 Edge，不用另外下载浏览器
    channel: "msedge",
    baseURL: `http://127.0.0.1:${PORT}`,
    locale: "zh-CN",
    trace: "retain-on-failure",
  },
  webServer: {
    command: `npm --prefix frontend run build && uv run uvicorn backend.api.main:app --host 127.0.0.1 --port ${PORT}`,
    cwd: path.resolve(import.meta.dirname, ".."),
    url: `http://127.0.0.1:${PORT}/api/health`,
    env: { CAPITAL_DB: DB },
    reuseExistingServer: false,
    timeout: 180_000,
  },
})
