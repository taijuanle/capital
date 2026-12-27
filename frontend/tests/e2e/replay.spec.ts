import { expect, test } from "@playwright/test"

test("历史重放：下开盘价买单，点下一天后 1 秒内成交并更新持仓", async ({ page }) => {
  await page.goto("/replay")
  await expect(page.getByLabel("从哪天开始")).toHaveValue("2021-02-18")
  await page.getByRole("button", { name: "开始重放" }).click()

  const today = page.locator("h1.num")
  await expect(today).toHaveText("2021-02-18")
  await expect(page.getByText("持仓", { exact: true }).locator("..")).toContainText("0 股")

  await page.getByPlaceholder("100").fill("100")
  await page.getByRole("button", { name: /下买单/ }).click()
  await expect(page.getByText(/挂单 1/)).toBeVisible()

  const t0 = Date.now()
  await page.getByRole("button", { name: "下一天", exact: true }).click()
  await expect(today).toHaveText("2021-02-19")
  expect(Date.now() - t0).toBeLessThan(1_000)
  await expect(page.getByText("持仓", { exact: true }).locator("..")).toContainText("100 股")
  await expect(page.getByText(/挂单 0/)).toBeVisible()
})
