import { expect, test } from "@playwright/test"

test("规则表单：复制我的方法、第一批改卖一半，保存后能在回测页选到并运行", async ({ page }) => {
  await page.goto("/rules?from=tpl.my_method")
  const name = page.getByPlaceholder("例如：我的方法 第一批卖一半")
  await expect(name).toHaveValue("我的方法（组合）（副本）")
  await name.fill("第一批卖一半")

  // 第 1 批卖出的比例：33.33% 改成 50%
  const firstBatch = page.locator("div.rounded-lg.border", { hasText: "第 1 批" }).first()
  await firstBatch.locator("input").first().fill("50")

  await page.getByRole("button", { name: "保存为我的规则" }).click()
  await expect(page).toHaveURL(/rules\?id=user\./)
  await expect(page.getByText("已保存“第一批卖一半”")).toBeVisible()

  await page.getByRole("link", { name: "去回测" }).click()
  await expect(page.getByLabel("策略")).toHaveText("第一批卖一半")
  await page.getByRole("button", { name: "运行回测" }).click()
  await expect(page).toHaveURL(/run=R/)
  await expect(page.getByText("总收益", { exact: true }).first()).toBeVisible()
})

test("规则表单：删掉所有卖出后保存，先弹出“只会买不会卖”确认", async ({ page }) => {
  await page.goto("/rules?from=builtin.ma_cross")
  await expect(page.getByPlaceholder("例如：我的方法 第一批卖一半")).toHaveValue("双均线（副本）")
  await page.getByRole("button", { name: "删除这一批" }).click()
  await page.getByRole("button", { name: "保存为我的规则" }).click()

  const dialog = page.getByRole("dialog")
  await expect(dialog).toContainText("这条规则只会买不会卖")
  await dialog.getByRole("button", { name: "回去加卖出" }).click()
  await expect(dialog).toBeHidden()
  await expect(page).toHaveURL(/from=builtin\.ma_cross/)

  await page.getByRole("button", { name: "保存为我的规则" }).click()
  await page.getByRole("dialog").getByRole("button", { name: "仍然保存" }).click()
  await expect(page).toHaveURL(/rules\?id=user\./)
})
