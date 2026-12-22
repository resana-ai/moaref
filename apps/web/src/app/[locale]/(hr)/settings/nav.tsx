import { getTranslations } from "next-intl/server";
import { AppLink } from "@/components/app-link";
import { companionEnabled } from "@/lib/features";

const TABS = ["", "ats", "payroll", "webhooks", "bots", "branding", "privacy", "companion"] as const;

/** Settings sections as links (each is its own page, so it works without JavaScript). */
export async function SettingsNav({ current }: { current: (typeof TABS)[number] }) {
  const t = await getTranslations("settings.tabs");
  // the browser companion needs the old Core (ADR 0020): its tab is there only when it is on
  const tabs = TABS.filter((tab) => tab !== "companion" || companionEnabled());
  return (
    <nav aria-label={t("label")} className="mb-6 flex gap-1 overflow-x-auto border-b border-line">
      {tabs.map((tab) => (
        <AppLink
          key={tab || "general"}
          href={`/settings${tab ? `/${tab}` : ""}`}
          aria-current={tab === current ? "page" : undefined}
          className="-mb-px whitespace-nowrap border-b-2 border-transparent px-3 py-2.5 text-sm font-medium text-muted hover:text-fg aria-[current=page]:border-product aria-[current=page]:text-product-fg"
        >
          {t(tab || "general")}
        </AppLink>
      ))}
    </nav>
  );
}
