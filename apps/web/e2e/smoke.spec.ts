import { expect, test } from "@playwright/test";
import { expectAccessible, signIn } from "./helpers";

test("landing page is RTL, accessible and leads to sign-in", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("link", { name: "ورود با رسانا" })).toBeVisible();
  await expectAccessible(page);
});

test("HR lands on the dashboard with queues and indicators", async ({ page }) => {
  await signIn(page, "admin");
  await expect(page.getByRole("heading", { level: 1, name: /^(عملکرد معرفی‌ها|Referral performance)$/ })).toBeVisible();
  await expect(page.getByRole("region", { name: /صف‌های کار|Work queues/ })).toBeVisible();
  await expect(page.getByText(/قیف معرفی|Referral funnel/).first()).toBeVisible();
  await expectAccessible(page);
});

test("an employee without an HR role goes to the portal", async ({ page }) => {
  await signIn(page, "reza", "/dashboard");
  await expect(page).toHaveURL(/\/me$/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});
