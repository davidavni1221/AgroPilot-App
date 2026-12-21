import { expect, test } from "@playwright/test";

test("a grower opens North block and sees today's recommendation", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: /North block/ }).click();

  await expect(page).toHaveURL(/\/plots\//);
  await expect(page.getByRole("heading", { level: 1, name: /^(Water for \d+ minutes|No irrigation today)$/ })).toBeVisible();
  await expect(page.getByText("North block", { exact: false }).first()).toBeVisible();
});
