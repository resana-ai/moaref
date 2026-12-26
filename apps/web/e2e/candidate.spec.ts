import { expect, test } from "@playwright/test";
import { expectAccessible, onlyOnce, signIn, signInAtResana } from "./helpers";

/** The candidate's side: the referral page, sign-in with their own Resana account at Resana Core, consent. */
test("a friend applies from a personal link", async ({ page }, testInfo) => {
  onlyOnce(testInfo);
  await signIn(page, "reza", "/me");
  await page.getByText("کارشناس فروش سازمانی").first().click();
  const url = (await page.locator("code").first().textContent()) ?? "";
  const code = url.split("/r/")[1] ?? "";
  await page.context().clearCookies();

  const english = `/en/apply/${code}?s=bale%2Bmobile`;
  await page.goto(english);
  const entry = page.locator('a[href^="/api/auth/login?returnTo="]').filter({ hasText: /sign in/i });
  await expect(entry).toBeVisible();
  const signInUrl = new URL((await entry.getAttribute("href")) ?? "", page.url());
  expect(signInUrl.searchParams.get("returnTo")).toBe(english);

  await page.goto(`/apply/${code}?s=bale`);
  await expect(page.getByRole("heading", { level: 1, name: "کارشناس فروش سازمانی" })).toBeVisible();
  await expect(page.getByText(/رضا احمدی/)).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("link", { name: "ورود با رسانا" }).click();
  await page.waitForURL((url) => url.pathname === "/signin");
  await signInAtResana(page, "tara");
  await expect(page).toHaveURL((url) => url.pathname === `/apply/${code}` && url.searchParams.get("s") === "bale");
  await expect(page.getByLabel(/نام و نام خانوادگی/)).toHaveValue("تارا شریفی");
  await page.getByRole("checkbox", { name: /موافقم/ }).check();
  await page.getByRole("button", { name: "ارسال" }).click();
  await expect(page.getByText("ثبت شد؛ ممنون!")).toBeVisible();
});

test("an inactive link explains itself", async ({ page }) => {
  await page.goto("/apply/ZZZZZZZZ");
  await expect(page.getByText(/این لینک دیگر فعال نیست|This link is no longer active/)).toBeVisible();
  await expectAccessible(page);
});
