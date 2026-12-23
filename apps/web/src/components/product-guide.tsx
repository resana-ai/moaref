"use client";

import { ManualLinks } from "./manual-links";
import {
  ArrowLeft,
  BookOpen,
  BookMarked,
  ChevronDown,
  CircleHelp,
  Cable,
  Network,
  Search,
  Share2,
  UserRoundCheck,
  Gift,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { guideTerms, useGuideSearch } from "./guide-search-keys";

import { ProductScene, useScene } from "@/components/product-scene";
import { Link } from "@/i18n/navigation";

export function ProductGuide() {
  const t = useTranslations("home.workflow");
  const locale = useLocale();
  const [query, setQuery] = useState("");
  const scene = useScene();
  const selected = scene.active ?? 0;
  const steps = [
    { label: t("task0.label"), body: t("task0.body"), Icon: Share2 },
    { label: t("task1.label"), body: t("task1.body"), Icon: UserRoundCheck },
    { label: t("task2.label"), body: t("task2.body"), Icon: Gift },
  ];
  const partners = (["0", "1", "2"] as const).map((i) => ({
    label: t(`name${i}`),
    body: t(`text${i}`),
  }));
  const groups = [
    {
      title: t("guide"),
      items: [
        { href: "#start", label: t("docs"), body: t("description"), Icon: BookOpen },
        ...steps.map((item, index) => ({ ...item, href: "#task-" + index })),
      ],
    },
    {
      title: t("connections"),
      items: [
        {
          href: "#resource-map",
          label: locale === "fa" ? "راهنمای محصول و API" : "Product resources & API",
          body: "Features handbook AI Copilot workflows OpenAPI REST OAuth developer docs دستیار هوش مصنوعی راهنما قابلیت‌ها مستندات توسعه‌دهندگان کارهای دستیار",
          Icon: BookMarked,
        },
        {
          href: `/reference/index.html?lang=${locale}&section=events`,
          label: locale === "fa" ? "اتصال‌ها" : "Integrations",
          body: "Events webhooks رویدادها اتصال",
          Icon: Cable,
        },
        ...partners.map((item, index) => ({
          ...item,
          href: "#partner-" + index,
          Icon: Network,
        })),
      ],
    },
    {
      title: t("help"),
      items: [{ href: "#support", label: t("task3.label"), body: t("task3.body"), Icon: CircleHelp }],
    },
  ];
  const term = guideTerms(query);
  const visible = groups
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => guideTerms(item.label + " " + item.body).includes(term)),
    }))
    .filter((group) => group.items.length > 0);

  const { field, onKeyDown } = useGuideSearch(
    query,
    () => setQuery(""),
    () => {
      const href = visible[0]?.items[0]?.href;
      if (!href) return null;
      if (!href.startsWith("#")) {
        document.getElementById("guide-first-chapter")?.click();
        return null;
      }
      const target = document.getElementById(href.slice(1));
      if (target instanceof HTMLDetailsElement) target.open = true;
      window.location.hash = href;
      return target;
    },
  );

  return (
    <div className="guide-layout">
      <aside className="guide-index" data-searching={term.length > 0} aria-label={t("docs")}>
        <label className="guide-search">
          <Search size={17} aria-hidden />
          <input
            ref={field}
            type="search"
            placeholder={t("search")}
            aria-label={t("search")}
            aria-keyshortcuts="/"
            value={query}
            onChange={(event) => setQuery(event.currentTarget.value)}
            onKeyDown={onKeyDown}
          />
          <kbd aria-hidden>/</kbd>
        </label>
        {visible.map((group) => (
          <details key={group.title} open>
            <summary>
              {group.title}
              <ChevronDown size={15} aria-hidden />
            </summary>
            {group.items.map(({ label, href, Icon }) => (
              <a
                key={href}
                href={href}
                id={href === visible[0]?.items[0]?.href ? "guide-first-chapter" : undefined}
                onClick={() => setQuery("")}
              >
                <Icon size={17} aria-hidden />
                <span>{label}</span>
              </a>
            ))}
          </details>
        ))}
        {visible.length === 0 && <p role="status">{t("empty")}</p>}
      </aside>
      <article className="product-guide">
        <header id="start" tabIndex={-1}>
          <div>
            <small>
              <BookOpen size={17} aria-hidden /> {t("name")}
            </small>
            <h1>{t("docs")}</h1>
            <p>{t("description")}</p>
            <Link className="enter" href="/">
              {t("back")} <ArrowLeft size={18} aria-hidden />
            </Link>
          </div>
          <div className="blueprint">
            <ProductScene scene={scene} view="reference" />
          </div>
        </header>
        <ManualLinks fa={locale === "fa"} />
        <section className="guide-steps">
          <h2>{t("guide")}</h2>
          <div>
            {steps.map(({ label, Icon }, index) => (
              <button
                type="button"
                key={label}
                aria-controls={"task-" + index}
                data-highlight={selected === index}
                {...scene.bindings(index)}
              >
                <svg width="80" height="62" viewBox="0 0 80 62" fill="none" aria-hidden>
                  <path d="M4 36L40 17L76 36V41L40 60L4 41Z" fill="var(--wash)" stroke="currentColor" />
                  <path d="M4 36L40 55L76 36M40 55V60" stroke="currentColor" />
                  <path d="M23 10L50 1L57 5V35L31 45L23 41Z" fill="var(--paper)" stroke="currentColor" />
                  <path d="M23 10L31 14L57 5M31 14V45" stroke="currentColor" />
                  <g transform="matrix(.76 -.28 0 .76 35 18)">
                    <Icon size={24} strokeWidth={1.6} />
                  </g>
                </svg>
                {label}
              </button>
            ))}
          </div>
          <p aria-live="polite">{steps[selected]?.body}</p>
        </section>
        <ol>
          {steps.map(({ label, body }, index) => (
            <li id={"task-" + index} key={label} tabIndex={-1}>
              <span aria-hidden>0{index + 1}</span>
              <div>
                <h2>{label}</h2>
                <p>{body}</p>
              </div>
            </li>
          ))}
        </ol>
        <h2>{t("connections")}</h2>
        <ol>
          {partners.map(({ label, body }, index) => (
            <li id={"partner-" + index} key={label} tabIndex={-1}>
              <Network size={18} aria-hidden />
              <div>
                <h3>{label}</h3>
                <p>{body}</p>
              </div>
            </li>
          ))}
        </ol>
        <details id="support" tabIndex={-1}>
          <summary>
            <CircleHelp aria-hidden size={20} />
            {t("task3.label")}
          </summary>
          <p>{t("task3.body")}</p>
        </details>
      </article>
    </div>
  );
}
