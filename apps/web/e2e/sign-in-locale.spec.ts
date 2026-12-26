import { expect, test } from "@playwright/test";

for (const locale of ["en", "fa"]) {
  test(`the ${locale} landing keeps the dashboard and language through Core sign-up`, async ({ page }) => {
    const prefix = locale === "en" ? "/en" : "";
    await page.goto((prefix || "/") + "?auth=failed");
    const retry = page.getByRole("link", { name: locale === "fa" ? "تلاش دوباره برای ورود" : "Retry sign-in" });
    await expect(retry).toHaveAttribute("href", "/api/auth/login?retry=" + locale);
    await page.goto(prefix || "/");
    const start = page.locator('a[href^="/api/auth/login"][href*="dashboard"]:visible').first();
    await expect(start).toBeVisible();
    const entry = new URL((await start.getAttribute("href")) ?? "", page.url());
    expect(entry.searchParams.get("returnTo")).toBe(prefix + "/dashboard");
    await start.click();
    await page.waitForURL((url) => url.pathname === "/signin");
    await expect(page.locator("html")).toHaveAttribute("lang", locale);
    await page.locator('a[href^="/signup?next="]').first().click();
    await page.waitForURL((url) => url.pathname === "/signup");
    await expect(page.locator("html")).toHaveAttribute("lang", locale);
    await expect(page.locator("html")).toHaveAttribute("dir", locale === "fa" ? "rtl" : "ltr");
  });
}
