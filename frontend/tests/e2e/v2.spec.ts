import { readFile } from "node:fs/promises"

import { expect, test, type Page } from "@playwright/test"

/** 茅台、双均线、2023–2024 年，点“运行回测”前的准备 */
async function prepareMaCross(page: Page) {
  await page.goto("/backtest")
  await page.getByLabel("策略").click()
  await page.getByRole("option", { name: "双均线", exact: true }).click()
  await page.getByLabel("开始").fill("2023-01-03")
  await page.getByLabel("结束").fill("2024-12-31")
}

async function run(page: Page) {
  await page.getByRole("button", { name: "运行回测" }).click()
  await expect(page).toHaveURL(/run=R/)
  await expect(page.getByText("总收益", { exact: true }).first()).toBeVisible()
}

test("参数稳健性：双均线跑一个 2×2 网格", async ({ page }) => {
  await prepareMaCross(page)
  await run(page)
  await page.getByRole("tab", { name: "参数稳健性" }).click()

  const set = async (i: number, from: string, to: string, step: string) => {
    await page.getByLabel("起点").nth(i).fill(from)
    await page.getByLabel("终点").nth(i).fill(to)
    await page.getByLabel("步长").nth(i).fill(step)
  }
  // 双均线的两个参数默认都已列出
  await set(0, "10", "20", "10")
  await set(1, "50", "60", "10")
  await expect(page.getByText("约 4 个组合")).toBeVisible()

  await page.getByRole("button", { name: "开始", exact: true }).click()
  await expect(page.getByRole("button", { name: "重新运行" })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText(/^4 组参数里，有 \d 组跑赢一直拿着不动/)).toBeVisible()
})

test("导出：回测结果的 HTML 报告可以下载", async ({ page }) => {
  await prepareMaCross(page)
  await run(page)
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "HTML 报告" }).first().click(),
  ])
  expect(download.suggestedFilename()).toMatch(/^回测报告_600519\.SH_双均线_R.+\.html$/)
  const html = await readFile(await download.path(), "utf-8")
  expect(html).toContain("<html")
  expect(html).toContain("贵州茅台")
})

test("交易费用：改佣金后能运行，结果说明写明改动，重新打开时回填", async ({ page }) => {
  await prepareMaCross(page)
  await page.getByRole("button", { name: /^交易费用/ }).click()
  await page.getByLabel("佣金率").fill("0.1")
  await run(page)
  await expect(page.getByText(/本次使用了自定义费用：佣金率 0\.1%（默认 0\.025%）/)).toBeVisible()

  await page.reload()
  await page.getByRole("button", { name: "交易费用（已改 1 项）" }).click()
  await expect(page.getByLabel("佣金率")).toHaveValue("0.1")
})
