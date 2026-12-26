import { expect, test } from "@playwright/test";
import { expectAccessible, SHARE_URL, signIn } from "./helpers";

test.describe("employee portal", () => {
  test("jobs with today's reward and the campaign", async ({ page }) => {
    await signIn(page, "reza", "/me");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByText("برنامه‌نویس اندروید").first()).toBeVisible();
    await expect(page.getByText(/پاداش ×۲|Reward ×2/).first()).toBeVisible();
    await expectAccessible(page);
  });

  test("my link: share buttons, cards and QR from moaref-share", async ({ page, request }) => {
    await signIn(page, "reza", "/me");
    await page
      .getByRole("link", { name: /لینک من|My link/ })
      .first()
      .click();
    const link = page.locator("code").first();
    await expect(link).toContainText("/r/");
    const url = (await link.textContent()) ?? "";
    const code = url.split("/r/")[1] ?? "";
    expect(code).toMatch(/^[0-9A-Za-z]{8}$/);
    const redirect = await request.get(`${SHARE_URL}/r/${code}?s=bale`, { maxRedirects: 0 });
    expect(redirect.status()).toBe(302);
    expect(redirect.headers().location).toContain(`/apply/${code}?s=bale`);
    const preview = await request.get(`${SHARE_URL}/r/${code}`, {
      headers: { "User-Agent": "TelegramBot (like TwitterBot)" },
    });
    expect(await preview.text()).toContain("og:title");
    await expect(page.getByRole("img", { name: /کارت مربع|Square share card/ })).toBeVisible();
  });

  test("my referrals and rewards", async ({ page }) => {
    await signIn(page, "reza", "/me/referrals");
    await expect(page.getByText(/سینا/).first()).toBeVisible();
    await page.goto("/me/rewards");
    await expect(page.getByText(/پرداخت‌شده|Paid/).first()).toBeVisible();
    await page.goto("/leaderboard");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expectAccessible(page);
  });
});
