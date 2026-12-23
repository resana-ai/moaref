"use client";

import {
  BadgeCheck,
  BookMarked,
  BookOpen,
  BriefcaseBusiness,
  CalendarCheck,
  ChevronDown,
  Cable,
  CodeXml,
  Columns3,
  FilePenLine,
  FileSpreadsheet,
  Languages,
  Link2,
  ListChecks,
  ListFilter,
  Network,
  Scale,
  Search,
  SlidersHorizontal,
  Sparkles,
  UserPlus,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { ProductIcon } from "@resana/ui/product-icon";
import { ThemeToggle } from "@resana/ui/theme";
import { BRAND_ID } from "@/lib/constants";
import { Link } from "@/i18n/navigation";

import { chapters } from "./feature-chapters";
import { guideTerms } from "./guide-search-keys";
import { navigateResources } from "./resource-keys";

function watchSection(update: () => void) {
  window.addEventListener("hashchange", update);
  window.addEventListener("popstate", update);
  return () => {
    window.removeEventListener("hashchange", update);
    window.removeEventListener("popstate", update);
  };
}

const chapterIcons: Record<string, typeof BookOpen> = {
  "program-rules": SlidersHorizontal,
  "program-terms": FilePenLine,
  "referable-jobs": BriefcaseBusiness,
  "share-link": Link2,
  "direct-referral": UserPlus,
  "referral-pipeline": Columns3,
  "review-queue": ListFilter,
  "reward-triage": CalendarCheck,
  "reward-approval": BadgeCheck,
  "payroll-batch": FileSpreadsheet,
  appeals: Scale,
};

const firstGroup = new Set([
  "program-rules",
  "program-terms",
  "referable-jobs",
  "share-link",
  "direct-referral",
  "referral-pipeline",
]);

export function PublicNav({ docs = false, next }: { docs?: boolean; next?: string }) {
  const t = useTranslations("home.workflow");
  const locale = useLocale();
  const home = "/";
  const other = locale === "fa" ? "en" : "fa";
  const menu = useRef<HTMLDetailsElement>(null);
  const [query, setQuery] = useState("");
  const fa = locale === "fa";
  const reference = "/reference/index.html?lang=" + locale;
  const term = guideTerms(query);
  const matches = chapters.filter(({ en, fa }) => guideTerms(en + " " + fa).includes(term));
  const section = useSyncExternalStore(
    watchSection,
    () => (docs ? window.location.search + window.location.hash : ""),
    () => "",
  );
  const language = fa ? "English" : "فارسی";
  const languageLabel = (
    <>
      <Languages size={18} aria-hidden />
      <span dir="ltr">{fa ? "EN" : "FA"}</span>
    </>
  );
  const groups = [
    { name: fa ? "راه‌اندازی و معرفی" : "Set up and refer", items: matches.filter((c) => firstGroup.has(c.id)) },
    { name: fa ? "بررسی و پاداش" : "Review and reward", items: matches.filter((c) => !firstGroup.has(c.id)) },
  ];
  const title = fa ? "معرفی نیرو" : "Referrals";
  const sections = [
    { key: "workflows", title: fa ? "گردش کارهای هوش مصنوعی" : "AI workflows", Icon: Sparkles },
    { key: "events", title: fa ? "اتصال‌ها" : "Integrations", Icon: Cable },
    { key: "api", title: fa ? "مستندات توسعه‌دهندگان" : "Developer docs", Icon: CodeXml },
  ] as const;
  const resources = fa ? "راهنما و منابع" : "Guides and resources";
  const searchLabel = fa ? "جست‌وجوی قابلیت‌ها" : "Search features";
  useEffect(() => {
    function closeOutside(event: PointerEvent) {
      if (menu.current?.open && !menu.current.contains(event.target as Node)) menu.current.open = false;
    }
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, []);

  return (
    <nav className="public-nav" aria-label={t("family")}>
      <Link href={home} className="wordmark" aria-label={t("name")}>
        <ProductIcon product={BRAND_ID} size={38} />
        <strong>{t("name")}</strong>
      </Link>
      <details
        ref={menu}
        onToggle={(event) => {
          if (!event.currentTarget.open) setQuery("");
          else if (!event.currentTarget.querySelector("a:focus,input:focus")) {
            event.currentTarget.querySelector(".nav-options")?.scrollTo?.(0, 0);
          }
        }}
        onKeyDown={navigateResources}
        onBlur={(e) => {
          if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget as Node)) e.currentTarget.open = false;
        }}
      >
        <summary>
          {title} <ChevronDown size={16} aria-hidden />
        </summary>
        <div className="nav-options">
          <label className="chapter-search">
            <Search size={18} aria-hidden />
            <input
              type="search"
              autoComplete="off"
              aria-label={searchLabel}
              placeholder={searchLabel}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key !== "Enter" || event.nativeEvent.isComposing || !term || !matches.length) return;
                event.preventDefault();
                menu.current
                  ?.querySelector<HTMLAnchorElement>('.chapter-group a[href*="section=handbook&item="]')
                  ?.click();
              }}
            />
          </label>
          {matches.length === 0 && (
            <p role="status" className="chapter-empty">
              {fa ? "قابلیتی پیدا نشد." : "No matching features."}
            </p>
          )}
          <div className="chapter-columns">
            {groups.map(
              ({ name, items }) =>
                items.length > 0 && (
                  <div role="group" aria-label={name} className="chapter-group" key={name}>
                    <span className="chapter-heading" aria-hidden>
                      {name}
                    </span>
                    {items.map((chapter) => {
                      const Icon = chapterIcons[chapter.id] ?? BookOpen;
                      return (
                        <a key={chapter.id} href={reference + "&section=handbook&item=" + chapter.id}>
                          <Icon size={17} aria-hidden />
                          <span>{fa ? chapter.fa : chapter.en}</span>
                        </a>
                      );
                    })}
                  </div>
                ),
            )}
            <div role="group" aria-label={resources} className="chapter-group">
              <span className="chapter-heading" aria-hidden>
                {resources}
              </span>
              <Link
                href={home + "#workflow"}
                onClick={() => {
                  if (menu.current) menu.current.open = false;
                }}
              >
                <ListChecks size={17} aria-hidden />
                {t("guide")}
              </Link>
              <Link
                href={home + "#connections"}
                onClick={() => {
                  if (menu.current) menu.current.open = false;
                }}
              >
                <Network size={17} aria-hidden />
                {t("connections")}
              </Link>
              <Link
                href="/docs"
                onClick={() => {
                  if (menu.current) menu.current.open = false;
                }}
              >
                <BookOpen size={17} aria-hidden />
                {t("docs")}
              </Link>
              <a href={reference + "&section=handbook"}>
                <BookMarked size={17} aria-hidden />
                {fa ? "راهنمای قابلیت‌ها" : "Feature handbook"}
              </a>
              {sections.map(({ key, title: label, Icon }) => (
                <a key={key} href={reference + "&section=" + key}>
                  <Icon size={17} aria-hidden />
                  <span>{label}</span>
                </a>
              ))}
            </div>
          </div>
        </div>
      </details>
      {sections.map(({ key, title: label }) => (
        <a key={key} className="section-link" href={reference + "&section=" + key}>
          {label}
        </a>
      ))}
      <Link className="docs-link" href="/docs">
        {t("docs")}
      </Link>
      <div className="public-tools">
        {docs ? (
          <a
            className="language"
            href={(fa ? "/en/docs" : "/docs") + section}
            aria-label={language}
            lang={other}
            hrefLang={other}
          >
            {languageLabel}
          </a>
        ) : (
          <Link
            className="language"
            href={next ? { pathname: home, query: { next } } : home}
            locale={other}
            aria-label={language}
          >
            {languageLabel}
          </Link>
        )}
        <ThemeToggle />
      </div>
    </nav>
  );
}
