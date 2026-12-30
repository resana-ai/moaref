import { expect, test } from "@playwright/test";
import { expectAccessible, onlyOnce, pickFilter, reveal, signIn } from "./helpers";

test.describe("HR panel", () => {
  test("referrals list, filters and a referral's detail", async ({ page }) => {
    await signIn(page, "admin", "/referrals");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const rows = page.locator("tbody tr");
    await expect(rows.first()).toBeVisible();
    const status = page.getByRole("combobox", { name: /همه‌ی وضعیت‌ها|All statuses/ });
    await reveal(page.getByRole("button", { name: /^(فیلترها|Filters)$/ }), status);
    await pickFilter(page, status, "hired", /status=hired/);
    await expect(rows).toHaveCount(3);
    await rows.first().getByRole("link").first().click();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByText(/سابقه‌ی وضعیت|Status history/)).toBeVisible();
    await expectAccessible(page);
  });

  test("status board and review queue", async ({ page }) => {
    await signIn(page, "admin", "/referrals/board");
    await expect(page.getByRole("region").first()).toBeVisible();
    await page.goto(page.url().replace(/\/referrals\/board.*/, "/review-queue"));
    await expect(page.getByText(/تعارض منافع|Conflicts of interest/).first()).toBeVisible();
    await expectAccessible(page);
  });

  test("program, jobs, campaigns, members and reports render", async ({ page }) => {
    await signIn(page, "admin", "/programs");
    await expect(page.getByText("برنامه‌ی معرفی ۱۴۰۵")).toBeVisible();
    await page.getByText("برنامه‌ی معرفی ۱۴۰۵").click();
    await expect(page.getByText(/قانون‌های پاداش|Reward rules/)).toBeVisible();
    for (const path of [
      "/jobs",
      "/campaigns",
      "/members",
      "/reports/funnel",
      "/reports/fairness",
      "/payroll",
      "/settings/ats",
    ]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    }
    await expectAccessible(page);
  });

  test("the reward forecast shows the months as a chart and as a table", async ({ page }) => {
    await signIn(page, "admin", "/rewards/forecast");
    await expect(page.getByRole("heading", { level: 1, name: /پیش‌بینی پاداش|Reward forecast/ })).toBeVisible();
    // three months back, this month and six ahead: ten columns, and the same ten rows in the table
    await expect(page.locator("li[data-month]")).toHaveCount(10);
    await expect(page.locator("tbody tr")).toHaveCount(10);
    await expect(page.locator('tbody tr[aria-current="true"]')).toHaveCount(1);
    await expectAccessible(page);
    await page.getByRole("link", { name: /^(۱۲ ماه|12 months)$/ }).click();
    await page.waitForURL(/ahead=12/);
    await expect(page.locator("li[data-month]")).toHaveCount(16);
  });

  test("a recruiter adds a note to a referral", async ({ page }, testInfo) => {
    onlyOnce(testInfo);
    await signIn(page, "recruiter", "/referrals?status=interviewing");
    await page.locator("tbody tr").first().getByRole("link").first().click();
    await page.getByLabel(/یادداشت تازه/).fill("تماس تلفنی گرفتم؛ برای مصاحبه‌ی دوم آماده است.");
    await page.getByRole("button", { name: "افزودن یادداشت" }).click();
    await expect(page.getByText("تماس تلفنی گرفتم؛ برای مصاحبه‌ی دوم آماده است.")).toBeVisible();
  });

  test("segregation of duties: HR confirms employment but cannot approve", async ({ page }) => {
    // HR (owner and program admin) holds no approver relation: no reward ever offers it "approve"
    await signIn(page, "admin", "/rewards");
    await page.locator("tbody tr").first().getByRole("link").first().click();
    await page.waitForURL(/\/rewards\/rwd_/);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("button", { name: "تأیید پاداش", exact: true })).toHaveCount(0);
  });

  test("the reward approver approves an eligible reward", async ({ page }, testInfo) => {
    onlyOnce(testInfo);
    await signIn(page, "approver", "/rewards?status=eligible");
    await page.locator("tbody tr").first().getByRole("link").first().click();
    await page.waitForURL(/\/rewards\/rwd_/);
    await page.getByRole("button", { name: "تأیید پاداش", exact: true }).click();
    const dialog = page.getByRole("alertdialog");
    await dialog.getByRole("button", { name: "تأیید پاداش", exact: true }).click();
    await expect(page.getByText("پاداش تأیید شد").first()).toBeVisible();
  });
});
