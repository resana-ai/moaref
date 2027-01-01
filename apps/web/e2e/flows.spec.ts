import { readFile } from "node:fs/promises";
import { expect, type Locator, type Page, test } from "@playwright/test";
import { atCore, onlyOnce, reveal, signIn } from "./helpers";

/**
 * The server actions and the BFF's own routes against the compose stack with Resana Core: forms
 * post through Next to moaref-api, files go to Core's storage and come back as downloads. Each
 * test changes demo data, so it runs once (desktop-fa).
 */
test.beforeEach(async ({}, testInfo) => onlyOnce(testInfo));

const toast = (page: Page, text: string | RegExp) => page.getByRole("status").filter({ hasText: text }).first();

test("HR exports the referrals list as CSV from Core's storage", async ({ page }) => {
  await signIn(page, "admin", "/referrals");
  const csv = page.getByRole("menuitem", { name: "CSV (یونیکد)" });
  await reveal(page.getByRole("button", { name: "خروجی" }), csv);
  const download = page.waitForEvent("download", { timeout: 60_000 });
  await csv.click();
  const file = await download;
  const text = await readFile((await file.path()) ?? "", "utf8");
  expect(text.split("\n").length).toBeGreaterThan(3);
  expect(text.charCodeAt(0)).toBe(0xfeff); // Excel opens it as UTF-8
  expect(text).toContain("رضا احمدی");
  await expect(toast(page, /ردیف آماده شد/)).toBeVisible();
});

test("HR checks a members CSV, then imports the good rows", async ({ page }) => {
  await signIn(page, "admin", "/members/import");
  const csv =
    "نام,موبایل,ایمیل,واحد\nنگار صالحی,09121234501,,فروش\nکاوه نوری,,kaveh@moaref.localhost,انبار\nبدون تماس,,,فروش\n";
  // a file picked while the page is still hydrating never reaches React: pick again until it shows
  await expect(async () => {
    await page.locator('input[type="file"]').setInputFiles({
      name: "members.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(csv, "utf8"),
    });
    await expect(page.getByText("members.csv")).toBeVisible({ timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
  await page.getByRole("button", { name: "بررسی فایل" }).click();
  await expect(page.getByText("۲ ردیف درست، ۱ ردیف با مشکل")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("row", { name: /^۳ / })).toBeVisible(); // the row without a mobile or e-mail
  await page.getByRole("button", { name: "ورود ۲ ردیف" }).click();
  await expect(toast(page, "۲ ردیف وارد شد")).toBeVisible({ timeout: 30_000 });
  await page.goto("/members?q=" + encodeURIComponent("نگار صالحی"));
  await expect(page.getByText("نگار صالحی").first()).toBeVisible();
});

test("HR invites a member and makes and revokes a group invite link", async ({ page }) => {
  await signIn(page, "admin", "/members");
  const dialog = page.getByRole("dialog", { name: "دعوت عضو" });
  await reveal(page.getByRole("button", { name: "دعوت عضو" }), dialog);
  await dialog.getByLabel(/نام/).first().fill("مینا کریمی");
  await dialog.getByLabel(/موبایل/).fill("09121234599");
  await dialog
    .getByRole("button", { name: /دعوت|ارسال|ثبت/ })
    .last()
    .click();
  await expect(toast(page, "دعوت فرستاده شد")).toBeVisible();
  await expect(dialog).toBeHidden();

  const links = page.getByRole("dialog", { name: "ساخت لینک" });
  await reveal(page.getByRole("button", { name: "ساخت لینک" }), links);
  await links.getByLabel(/دامنه‌های مجاز/).fill("moaref.localhost");
  await links.getByRole("button", { name: /ساخت/ }).last().click();
  await expect(toast(page, "لینک دعوت ساخته شد")).toBeVisible();
  await page.getByRole("button", { name: "باطل کردن" }).first().click();
  await expect(toast(page, "لینک باطل شد")).toBeVisible();
});

async function pick(page: Page, dialog: Locator, name: "starts_on" | "ends_on", iso: string) {
  const field = dialog.getByLabel(name === "starts_on" ? "شروع" : "پایان");
  await field.click();
  await expect(field).toHaveAttribute("aria-expanded", "true");
  const target = await field.getAttribute("aria-controls");
  if (!target) throw new Error("The date field must identify its calendar");
  const calendar = page.locator(`[id="${target}"]`);
  await expect(calendar.getByRole("grid")).toBeVisible();
  const day = calendar.locator(`button[data-iso="${iso}"]`);
  const first = calendar.locator("button[data-iso]").first();
  for (let turn = 0; turn < 60 && !(await day.count()); turn += 1) {
    const start = await first.getAttribute("data-iso");
    if (!start) throw new Error("The calendar must expose the first day of the month");
    await calendar.getByRole("button", { name: start > iso ? "ماه قبل" : "ماه بعد" }).click();
    await expect(first).not.toHaveAttribute("data-iso", start);
  }
  await day.click();
  await expect(field).toHaveAttribute("aria-expanded", "false");
  await expect(dialog.locator(`input[name="${name}"]`)).toHaveValue(iso);
  await expect(calendar).toHaveCount(0);
}

// Keep the range open on both sides of Tehran midnight, even across a year boundary.
function campaignDay(now: number, offset: number) {
  return new Date(now + offset * 86_400_000).toISOString().slice(0, 10);
}

test("an expired campaign stays in the form with an explanation at the end date", async ({ page }) => {
  await signIn(page, "admin", "/campaigns");
  const dialog = page.getByRole("dialog", { name: "کمپین تازه" });
  await reveal(page.getByRole("button", { name: "کمپین تازه" }), dialog);
  await dialog.getByLabel("نام کمپین").fill("کمپین گذشته");
  const now = Date.now();
  await pick(page, dialog, "starts_on", campaignDay(now, -9));
  await pick(page, dialog, "ends_on", campaignDay(now, -2));
  await dialog.getByRole("button", { name: "کمپین تازه" }).click();
  await expect(dialog.getByText("کمپین در این تاریخ تمام شده است.", { exact: false })).toBeVisible();
});

test("HR creates a campaign and ends it early", async ({ page }) => {
  await signIn(page, "admin", "/campaigns");
  const dialog = page.getByRole("dialog", { name: "کمپین تازه" });
  await reveal(page.getByRole("button", { name: "کمپین تازه" }), dialog);
  const name = `کمپین کوتاه ${Date.now().toString(36)}`;
  await dialog.getByLabel("نام کمپین").fill(name);
  // one job only, so the other tests' rewards stay as seeded
  for (const title of ["تحلیل‌گر داده", "کارشناس پشتیبانی مشتریان", "کارشناس فروش سازمانی", "برنامه‌نویس اندروید"]) {
    await dialog.getByRole("checkbox", { name: title }).uncheck();
  }
  const now = Date.now();
  await pick(page, dialog, "starts_on", campaignDay(now, -1));
  await pick(page, dialog, "ends_on", campaignDay(now, 7));
  await dialog.getByRole("button", { name: "کمپین تازه" }).click();
  await expect(toast(page, "کمپین ساخته شد")).toBeVisible();
  await page.getByRole("link", { name }).click();
  await page.waitForURL(/\/campaigns\/[^/?]+$/);
  const end = page.getByRole("dialog", { name: "پایان زودتر" });
  await reveal(page.getByRole("button", { name: "پایان زودتر" }), end);
  await end.getByLabel(/دلیل/).fill("آگهی زودتر پر شد");
  await end.getByRole("button", { name: "پایان زودتر" }).click();
  await expect(toast(page, "کمپین پایان یافت")).toBeVisible();
});

test("HR opens a job, pauses it and closes it", async ({ page }) => {
  await signIn(page, "admin", "/jobs");
  const dialog = page.getByRole("dialog", { name: "آگهی تازه" });
  await reveal(page.getByRole("button", { name: "آگهی تازه" }), dialog);
  const title = `کارشناس آزمون ${Date.now().toString(36)}`;
  await dialog.getByLabel("عنوان شغل").fill(title);
  await dialog.getByLabel(/واحد/).fill("کیفیت");
  await dialog.getByRole("button", { name: "آگهی تازه" }).click();
  await expect(toast(page, "آگهی ساخته شد")).toBeVisible();
  await page.getByRole("link", { name: title }).click();
  await page.waitForURL(/\/jobs\/rjob_/);
  await page.getByRole("button", { name: "توقف" }).click();
  await expect(toast(page, "آگهی متوقف شد")).toBeVisible();
  await page.getByRole("button", { name: "بستن آگهی" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "بستن آگهی" }).click();
  await expect(toast(page, "آگهی بسته شد")).toBeVisible();
});

test("HR adds a webhook, sends a test, turns it off and deletes it", async ({ page }) => {
  await signIn(page, "admin", "/settings/webhooks");
  const dialog = page.getByRole("dialog", { name: "وب‌هوک تازه" });
  await reveal(page.getByRole("button", { name: "وب‌هوک تازه" }), dialog);
  const url = `http://web:3000/api/healthz?hook=${Date.now().toString(36)}`;
  await dialog.getByLabel("آدرس").fill(url);
  await dialog.getByRole("button", { name: "وب‌هوک تازه" }).click();
  await expect(toast(page, "وب‌هوک ساخته شد")).toBeVisible();
  const card = page.locator('[data-slot="card"]').filter({ hasText: url });
  await card.getByRole("button", { name: "ارسال آزمایشی" }).click();
  await expect(toast(page, /آزمایشی|ناموفق|خطا/)).toBeVisible();
  await card.getByRole("button", { name: "غیرفعال‌سازی" }).click();
  await expect(card.getByText("غیرفعال", { exact: true })).toBeVisible();
  await card.getByRole("button", { name: "حذف" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "حذف" }).click();
  await expect(page.getByText(url)).toHaveCount(0);
});

test("HR checks that Resana reaches Moaref's bot hook", async ({ page }) => {
  await signIn(page, "admin", "/settings/bots");
  await expect(page.getByText("باتی وصل نیست")).toBeVisible();
  // Core's worker posts a signed ping to the API's hook; the action waits for Core's report
  const delivered = toast(page, "رسانا به آدرس بات معرف رسید (HTTP 200)");
  await expect(async () => {
    if (!(await delivered.isVisible())) await page.getByRole("button", { name: "آزمایش اتصال" }).click();
    await expect(delivered).toBeVisible({ timeout: 20_000 });
  }).toPass({ timeout: 60_000 });
});

test("HR downloads a payroll file through the web app", async ({ page }) => {
  await signIn(page, "admin", "/payroll");
  await page.locator("tbody tr").first().getByRole("link").first().click();
  await page.waitForURL(/\/payroll\/pbat_/);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "دانلود فایل" }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/\.(csv|xlsx)$/);
});

test("a recruiter opens a résumé through a short link from Core", async ({ page }) => {
  await signIn(page, "recruiter", "/referrals?status=in_review");
  await page.locator("tbody tr").filter({ hasText: "تحلیل‌گر داده" }).first().getByRole("link").first().click();
  await page.waitForURL(/\/referrals\/ref_/);
  const id = new URL(page.url()).pathname.split("/").at(-1) ?? "";
  await expect(page.locator(`a[href="/api/referrals/${id}/resume"]`)).toBeVisible();
  const link = await page.request.get(`/api/referrals/${id}/resume`, { maxRedirects: 0 });
  expect(link.status()).toBe(307);
  expect(link.headers()["cache-control"]).toContain("no-store");
  const file = await page.request.get(link.headers().location ?? "");
  expect(file.ok()).toBe(true);
  expect((await file.body()).subarray(0, 5).toString()).toBe("%PDF-");
});

test("an employee makes a link, revokes it, and saves preferences", async ({ page }) => {
  await signIn(page, "leila", "/me");
  const job = page.getByRole("listitem").filter({ hasText: "انباردار" });
  await job.getByRole("button", { name: "لینک من را بساز" }).click();
  await page.waitForURL(/\/me\/jobs\//); // the new link opens with its share buttons
  await expect(page.locator("code").first()).toContainText("/r/");
  await page.getByRole("button", { name: "باطل کردن لینک" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: /باطل/ }).click();
  await expect(toast(page, "لینک باطل شد")).toBeVisible();
  await expect(page.getByText("هنوز برای این آگهی لینک نساخته‌اید.")).toBeVisible();

  await page.goto("/me/settings");
  await expect(page.getByText("سازمان شما هنوز بات بله یا تلگرام را وصل نکرده است.")).toBeVisible();
  await page.getByRole("switch", { name: /جدول رده‌بندی/ }).click();
  await page.getByRole("button", { name: "ذخیره" }).click();
  await expect(toast(page, "ذخیره شد")).toBeVisible();
});

test("the web app forwards public API calls and signs people out", async ({ page }) => {
  const missing = await page.request.get("/api/v1/public/apply/ZZZZZZZZ");
  expect(missing.status()).toBe(410); // no such link: the API's problem, passed through as it is
  expect(missing.headers()["content-type"]).toContain("json");
  expect((await missing.json()).status).toBe(410);

  await signIn(page, "hamid", "/me");
  await page.getByRole("button", { name: "حساب کاربری" }).click();
  await page.getByRole("menuitem", { name: "خروج" }).click();
  // Core ends its session and sends the browser back to Moaref's registered address, not to its
  // own sign-in page (that is what it does with an unregistered address or without client_id)
  await page.waitForURL((url) => !atCore(url) && !url.pathname.startsWith("/api/auth"));
  const cookies = await page.context().cookies();
  expect(cookies.filter((c) => c.name === "moaref_session")).toEqual([]);
  // the session at Core is gone too: a fresh visit asks for the password, not a silent sign-in
  await page.goto("/me");
  await page.waitForURL((url) => atCore(url) && url.pathname === "/signin");
  await expect(page.locator('form[action="/signin"] input[name=password]')).toBeVisible();
});
