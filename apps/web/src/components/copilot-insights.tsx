import "server-only";
import { buttonVariants } from "@resana/ui/button";
import { IconTile } from "@resana/ui/icon-tile";
import { Skeleton } from "@resana/ui/skeleton";
import { cookies } from "next/headers";
import { CopilotLauncher } from "@/components/copilot-launcher";
import { coreBase } from "@/components/company-theme";
import { SESSION_COOKIE } from "@/lib/constants";
import { copilotUrl, hireCopilotUrl } from "@/lib/copilot";
import { getMe } from "@/lib/session";

export interface Suggestion {
  title: string;
  detail: string;
  goal: string;
}

export interface Briefing {
  headline: string;
  items: Suggestion[];
}

const TEXT = {
  en: {
    title: "Copilot briefing",
    open: "Ask Copilot",
    note: "From what you can see here, refreshed every 15 minutes.",
  },
  fa: {
    title: "گزارش دستیار",
    open: "از دستیار بپرس",
    note: "بر پایه‌ی آنچه اینجا می‌بینید؛ هر ۱۵ دقیقه به‌روز می‌شود.",
  },
};

function text(value: unknown, limit: number): string {
  return typeof value === "string" ? value.trim().slice(0, limit) : "";
}

export function sanitize(data: unknown): Briefing | null {
  if (!data || typeof data !== "object") return null;
  const record = data as { headline?: unknown; items?: unknown };
  const items = (Array.isArray(record.items) ? record.items : [])
    .map((item) => {
      const value = (item ?? {}) as Record<string, unknown>;
      return { title: text(value.title, 120), detail: text(value.detail, 400), goal: text(value.goal, 600) };
    })
    .filter((item) => item.title && item.goal)
    .slice(0, 4);
  const headline = text(record.headline, 300);
  return headline || items.length ? { headline, items } : null;
}

export function askHref(copilot: string, product: string, lang: "fa" | "en", _goal: string): string {
  return `${copilot}?${new URLSearchParams({ from: product, lang })}`;
}

export async function loadBriefing(orgId: string, product: string, lang: "fa" | "en"): Promise<Briefing | null> {
  const base = coreBase();
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!base || !token) return null;
  try {
    const response = await fetch(
      `${base}/platform/v1/copilot/briefing?${new URLSearchParams({ product, locale: lang })}`,
      {
        headers: { Authorization: `Bearer ${token}`, "X-Resana-Org": orgId },
        cache: "no-store",
        signal: AbortSignal.timeout(15000),
      },
    );
    return response.ok ? sanitize(await response.json()) : null;
  } catch {
    return null;
  }
}

/** Holds the briefing's place while Copilot writes it. */
export function BriefingSkeleton() {
  return (
    <div aria-hidden className="ai-ring mb-6 rounded-card p-5">
      <div className="flex items-start gap-3">
        <Skeleton className="size-10 rounded-xl" />
        <div className="flex-1 space-y-2 pt-1">
          <Skeleton className="h-3 w-32" />
          <Skeleton className="h-5 w-4/5" />
        </div>
      </div>
      <div className="mt-4 grid gap-2 sm:grid-cols-2">
        <Skeleton className="h-16" />
        <Skeleton className="h-16" />
      </div>
    </div>
  );
}

export async function CopilotInsights({ product, locale }: { product: string; locale: string }) {
  const launcher = hireCopilotUrl();
  const copilot = copilotUrl();
  if (!launcher && !copilot) return null;
  const me = await getMe();
  if (!me?.org_id) return null;
  if (launcher) return <CopilotLauncher base={launcher} org={me.org_id} locale={locale} />;
  if (!copilot) return null;
  const lang = locale === "fa" ? "fa" : "en";
  const briefing = await loadBriefing(me.org_id, product, lang);
  if (!briefing) return null;
  const t = TEXT[lang];
  return (
    <section aria-labelledby="copilot-insights" className="ai-ring mb-6 rounded-card p-5">
      <div className="flex flex-wrap items-start gap-3">
        <IconTile tone="ai">
          <svg
            viewBox="0 0 24 24"
            className="ai-spark"
            fill="none"
            stroke="currentColor"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z" />
            <path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z" />
          </svg>
        </IconTile>
        <div className="min-w-0 flex-1 basis-64">
          <h2 id="copilot-insights" className="eyebrow text-ai-fg">
            {t.title}
          </h2>
          {briefing.headline ? (
            <p className="mt-1 text-pretty text-base font-medium leading-relaxed" dir="auto">
              {briefing.headline}
            </p>
          ) : null}
        </div>
        <a
          href={askHref(copilot, product, lang, "")}
          target="_blank"
          rel="noopener"
          className={buttonVariants({ variant: "ai", size: "sm" })}
        >
          {t.open}
        </a>
      </div>
      {briefing.items.length ? (
        <ul className="motion-list mt-4 grid gap-2 sm:grid-cols-2">
          {briefing.items.map((item) => (
            <li key={item.goal}>
              <a
                href={askHref(copilot, product, lang, item.goal)}
                target="_blank"
                rel="noopener"
                className="motion-lift group flex h-full flex-col gap-1 rounded-xl border border-line bg-bg px-4 py-3 hover:border-ai/40"
              >
                <span className="flex items-start justify-between gap-2 text-sm font-semibold" dir="auto">
                  {item.title}
                  <span aria-hidden className="shrink-0 text-muted transition-colors group-hover:text-ai-fg">
                    ↗
                  </span>
                </span>
                {item.detail ? (
                  <span className="line-clamp-2 text-sm text-muted" dir="auto">
                    {item.detail}
                  </span>
                ) : null}
              </a>
            </li>
          ))}
        </ul>
      ) : null}
      <p className="mt-3 text-xs text-muted">{t.note}</p>
    </section>
  );
}
