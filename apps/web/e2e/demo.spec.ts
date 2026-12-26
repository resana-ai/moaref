import { expect, type Page, test } from "@playwright/test";
import { signIn } from "./helpers";

/**
 * README media (docs.yml → docs/media): the English panel in light and dark, the employee portal
 * on a phone, and one recording per main scenario of the product doc. Demo data only
 * (make seed-demo); never real people. The README shows the screenshots; names and titles in them
 * are whatever the demo data holds.
 */
const MEDIA = "../../docs/media";

async function shot(page: Page, name: string, fullPage = false) {
  // streamed sections show skeletons first; capture only once every one has resolved
  await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0, { timeout: 15_000 });
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${MEDIA}/${name}.png`, fullPage });
}

async function saveVideo(page: Page, name: string) {
  await page.waitForTimeout(1200); // let the final state stay on screen in the GIF
  const video = page.video();
  await page.close();
  await video?.saveAs(`test-results/videos/${name}.webm`);
}

test.describe("screenshots", () => {
  test.use({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 });

  for (const colorScheme of ["light", "dark"] as const) {
    test(`HR home (${colorScheme})`, async ({ page }) => {
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await signIn(page, "admin", "/en/dashboard");
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await shot(page, `screenshot-${colorScheme}`);
    });
  }

  test("HR panel pages", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    await signIn(page, "admin", "/en/referrals");
    await shot(page, "hr-referrals");
    await page.goto("/en/referrals/board");
    await shot(page, "hr-board");
    await page.goto("/en/rewards/due");
    await shot(page, "hr-rewards-due");
    await page.goto("/en/rewards/forecast");
    await shot(page, "hr-rewards-forecast", true);
    await page.goto("/en/reports/funnel");
    await shot(page, "hr-report-funnel");
  });
});

test.describe("mobile", () => {
  test.use({ viewport: { width: 412, height: 915 }, deviceScaleFactor: 2.625, isMobile: true, hasTouch: true });

  test("employee portal on a phone", async ({ page }) => {
    await signIn(page, "reza", "/en/me");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await shot(page, "mobile-home");
    await page.goto("/en/me/refer");
    await shot(page, "mobile-refer");
    await page.goto("/en/me/referrals");
    await shot(page, "mobile-referrals");
    await page.goto("/en/leaderboard");
    await shot(page, "mobile-leaderboard");
  });
});

/** Each flow saves its video as test-results/videos/<name>.webm; docs/make-gifs.sh converts it. */
test.describe("flows", () => {
  test.use({ viewport: { width: 412, height: 860 }, isMobile: true, hasTouch: true });

  test("demo-share-link: an employee shares a personal link", async ({ page }) => {
    await signIn(page, "zahra", "/me");
    await page.waitForTimeout(800);
    await page.getByText("انباردار").first().click();
    await page.waitForURL(/\/me\/jobs\//);
    await page.waitForTimeout(900);
    await page.mouse.wheel(0, 500);
    await page.waitForTimeout(900);
    await saveVideo(page, "demo-share-link");
  });

  test("demo-direct-referral: refer a friend by mobile number", async ({ page }) => {
    await signIn(page, "hamid", "/me/refer");
    await page.waitForTimeout(600);
    await page.getByLabel(/نام دوستتان/).pressSequentially("نیلوفر مرادی", { delay: 40 });
    await page.getByLabel(/موبایل/).pressSequentially("09121110099", { delay: 40 });
    await page.getByLabel(/رابطه‌ی شما/).selectOption("former_colleague");
    await page.waitForTimeout(500);
    await page.getByRole("button", { name: "ارسال دعوت" }).click();
    await expect(page.getByText("دعوت فرستاده شد").first()).toBeVisible();
    await saveVideo(page, "demo-direct-referral");
  });
});

test.describe("desktop flows", () => {
  test.use({ viewport: { width: 1280, height: 800 } });

  test("demo-review: HR moves a referral forward", async ({ page }) => {
    await signIn(page, "recruiter", "/referrals/board");
    await page.waitForTimeout(900);
    await page.goto("/referrals?status=in_review");
    await page.locator("tbody tr").first().getByRole("link").first().click();
    await page.waitForURL(/\/referrals\/ref_/);
    await page.waitForTimeout(700);
    await page.getByRole("button", { name: "تغییر وضعیت" }).click();
    await page.getByRole("dialog").getByRole("combobox").selectOption("interviewing");
    await page.waitForTimeout(500);
    await page.getByRole("dialog").getByRole("button", { name: "ذخیره" }).click();
    await expect(page.getByText("وضعیت به‌روز شد").first()).toBeVisible();
    await saveVideo(page, "demo-review");
  });
});
