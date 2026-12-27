import { expect, test } from "@playwright/test"

test("单股回测：选茅台和双均线，5 秒内出结果，重新打开结果不变", async ({ page }) => {
  await page.goto("/backtest")
  await page.getByLabel("策略").click()
  await page.getByRole("option", { name: "双均线", exact: true }).click()
  await page.getByLabel("开始").fill("2020-08-03")

  const t0 = Date.now()
  await page.getByRole("button", { name: "运行回测" }).click()
  await expect(page).toHaveURL(/run=R/)
  const total = page.getByText("总收益", { exact: true }).first()
  await expect(total).toBeVisible()
  expect(Date.now() - t0).toBeLessThan(5_000)

  // 资金曲线、成交、阻挡记录都在
  await expect(page.locator("canvas").first()).toBeVisible()
  await expect(page.getByRole("tab", { name: /^成交 \d+/ })).toBeVisible()
  await expect(page.getByRole("tab", { name: /^被规则挡住/ })).toBeVisible()

  // K 线等其余部分异步加载，等请求都结束再比较
  await page.waitForLoadState("networkidle")
  const before = await page.locator("main").innerText()
  await page.reload()
  await expect(total).toBeVisible()
  await page.waitForLoadState("networkidle")
  expect(await page.locator("main").innerText()).toBe(before)
})

test("策略说明可以从回测页打开，四部分齐全", async ({ page }) => {
  await page.goto("/backtest")
  await page.getByRole("link", { name: "完整说明" }).click()
  await expect(page).toHaveURL(/\/guide\?id=builtin\.buy_hold/)
  for (const part of ["规则", "适合什么行情", "参数", "来源"]) {
    await expect(page.getByRole("heading", { name: part, exact: true })).toBeVisible()
  }
})
