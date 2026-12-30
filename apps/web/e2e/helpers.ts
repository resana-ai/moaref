import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { type Cookie, expect, type Locator, type Page, type TestInfo, test } from "@playwright/test";

/**
 * The demo people `make seed-demo` signs up in Resana Core (scripts/seed_demo.py): HR (admin),
 * the reward approver, the recruiter and the hiring manager, the employees reza, ali, zahra,
 * hamid and leila, and the people being referred (sina, parisa, … and tara, left for the apply flow).
 */
export type Person =
  "admin" | "approver" | "recruiter" | "manager" | "reza" | "ali" | "zahra" | "hamid" | "leila" | "tara";
const DOMAIN = process.env.SEED_DOMAIN ?? "moaref.localhost";
const PASSWORD = process.env.SEED_PASSWORD ?? "Moaref-Demo-Pass-2026";
const CORE = process.env.CORE_URL ?? "http://localhost:8080";

// Each person's session at Resana Core, kept for the whole run the way a browser keeps it and
// shared by every worker and project: a test that signs in again goes through /oauth/authorize
// without typing the password. Core allows 30 password sign-ins a minute from one address, and every
// test here comes from one. Playwright empties test-results when a run starts; a session Core no
// longer knows just leads to its sign-in page again.
const SESSIONS = path.resolve(process.env.RESANA_SESSIONS_DIR ?? "test-results/.resana-sessions");

function savedSession(who: Person): Cookie[] {
  try {
    return JSON.parse(readFileSync(path.join(SESSIONS, `${who}.json`), "utf8")) as Cookie[];
  } catch {
    return [];
  }
}

function saveSession(who: Person, cookies: Cookie[]) {
  mkdirSync(SESSIONS, { recursive: true });
  const file = path.join(SESSIONS, `${who}.json`);
  writeFileSync(`${file}.${process.pid}`, JSON.stringify(cookies));
  renameSync(`${file}.${process.pid}`, file); // whole files only: another worker may be reading
}

export const atCore = (url: URL) => url.origin === new URL(CORE).origin;

/**
 * Core's own sign-in page, as a person fills it in: the e-mail and password of a seeded person.
 * Waits until the browser has left Core again.
 */
export async function signInAtResana(page: Page, who: Person) {
  const form = page.locator('form[action="/signin"]');
  await form.locator("input[name=email]").fill(`${who}@${DOMAIN}`);
  await form.locator("input[name=password]").fill(PASSWORD);
  await form.locator("button[type=submit]").click();
  await page.waitForURL((url) => !atCore(url) && !url.pathname.startsWith("/api/auth"));
  saveSession(
    who,
    (await page.context().cookies(CORE)).filter((cookie) => cookie.name.startsWith("resana_")),
  );
}

/**
 * «Sign in with Resana» as a person would: the web app sends the browser to Resana Core's
 * /oauth/authorize; Core shows its own sign-in page unless the person is still signed in there,
 * and the browser comes back to Moaref with a session.
 */
export async function signIn(page: Page, who: Person, returnTo = "/dashboard") {
  await page.context().addCookies(savedSession(who));
  await page.goto(`/api/auth/login?returnTo=${encodeURIComponent(returnTo)}`);
  await page.waitForURL(
    (url) => (atCore(url) && url.pathname === "/signin") || (!atCore(url) && !url.pathname.startsWith("/api/auth")),
  );
  if (atCore(new URL(page.url()))) await signInAtResana(page, who);
}

export async function expectAccessible(page: Page) {
  // the title is streamed with the page's metadata and can land after the content
  await expect(page).toHaveTitle(/\S/);
  await page.evaluate(async () => {
    await document.fonts.ready;
    const entering = document.getAnimations().filter((animation) => {
      const duration = animation.effect?.getComputedTiming().endTime;
      return animation.playState === "running" && typeof duration === "number" && duration <= 1000;
    });
    await Promise.allSettled(entering.map((animation) => animation.finished));
  });
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag22aa"]).analyze();
  expect(results.violations).toEqual([]);
}

/** Tests that change demo data run once, in the Persian desktop project. */
export function onlyOnce(testInfo: TestInfo) {
  test.skip(testInfo.project.name !== "desktop-fa", "changes demo data; runs in desktop-fa only");
}

/** The share-link service, when it is not behind the same host as the web app (local runs). */
export const SHARE_URL = process.env.SHARE_URL ?? "http://localhost:8081";

/**
 * Picks an option in a filter bound to the URL. A change made while the page is still hydrating
 * never reaches React (slow phones), so pick again until the URL follows.
 */
export async function pickFilter(page: Page, select: Locator, value: string, url: RegExp) {
  await expect(async () => {
    await select.selectOption(value);
    await expect(page).toHaveURL(url, { timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
}

/**
 * Clicks a control that opens something (a dialog, a menu) until it shows: a click that lands while
 * the page is still hydrating never reaches React.
 */
export async function reveal(trigger: Locator, shown: Locator) {
  await expect(async () => {
    if (!(await shown.isVisible())) await trigger.click();
    await expect(shown).toBeVisible({ timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
}
