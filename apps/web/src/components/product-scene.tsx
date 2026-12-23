"use client";

import { ArrowLeft, ArrowUpRight, Maximize2, Pin, Sparkles, X } from "lucide-react";
import { type Device, deviceScene } from "@resana/ui/iso/devices";
import { IsoPicture } from "@resana/ui/iso/picture";
import { useLocale, useTranslations } from "next-intl";
import { useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { reviewHref } from "@/lib/copilot-link";

const illustrate = (...devices: [Device, Device, Device]) =>
  deviceScene(devices.map((device, index) => ({ id: String(index), device })));
const pictures = {
  landing: illustrate("campus", "people", "reward"),
  desk: illustrate("board", "identity", "billing"),
  collection: illustrate("campus", "compare", "reward"),
  reference: illustrate("journal", "cardfile", "receipt"),
};

export function useScene() {
  const [preview, setPreview] = useState<number | null>(null);
  const [pinned, setPinned] = useState<number | null>(null);
  const active = preview ?? pinned;
  const toggle = (index: number) => {
    setPinned(pinned === index ? null : index);
    setPreview(null);
  };
  const bindings = (index: number) => ({
    "aria-pressed": pinned === index,
    "data-selected": active === index,
    "data-scene-step": index,
    onClick: () => toggle(index),
    onPointerEnter: () => setPreview(index),
    onPointerLeave: () => setPreview(null),
    onFocus: () => setPreview(index),
    onBlur: () => setPreview(null),
    onKeyDown: (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.nativeEvent.isComposing) return;
      if (event.key === "Escape") {
        setPreview(null);
        setPinned(null);
        return;
      }
      const steps = event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>(
        ":scope > button[data-scene-step]",
      );
      if (!steps?.length) return;
      const rtl = getComputedStyle(event.currentTarget).direction === "rtl";
      let next: number;
      if (event.key === (rtl ? "ArrowLeft" : "ArrowRight")) next = (index + 1) % steps.length;
      else if (event.key === (rtl ? "ArrowRight" : "ArrowLeft")) next = (index + steps.length - 1) % steps.length;
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = steps.length - 1;
      else return;
      event.preventDefault();
      steps[next]?.focus();
    },
  });
  return { active, pinned, bindings, show: setPreview, toggle };
}

export function ProductScene({
  scene,
  controller,
  collection = false,
  view,
}: {
  view?: keyof typeof pictures;
  collection?: boolean;
  scene?: ReturnType<typeof useScene>;
  controller?: ReturnType<typeof useScene>;
}): React.JSX.Element {
  const section = view ?? (scene ? "landing" : controller ? "collection" : "desk");
  const localScene = useScene();
  const dialog = useRef<HTMLDialogElement>(null);
  const [expanded, setExpanded] = useState(false);
  const { active, pinned, bindings, show, toggle } = scene ?? controller ?? localScene;
  const fa = useLocale() === "fa";
  const t = useTranslations("home.workflow");
  const guide = section === "reference";
  const labels = guide
    ? [t("task0.label"), t("task1.label"), t("task2.label")]
    : collection
      ? chapters.map((step) => (fa ? step[2] : step[1]))
      : [t("step0.label"), t("step1.label"), t("step2.label")];
  const parts = collection ? labels : [t("part0"), t("part1"), t("part2")];
  const at = (id: string | null) => (id !== null && /^[0-2]$/.test(id) ? Number(id) : null);
  return (
    <div className="product-scene">
      <IsoPicture
        scene={pictures[section]}
        active={active === null ? null : String(active)}
        onHover={(id) => show(at(id))}
        onPress={(id) => {
          const step = at(id);
          if (step !== null) toggle(step);
        }}
      >
        {labels.map((label, index) => (
          <button
            type="button"
            key={label}
            data-pin={index}
            data-near={active === index || undefined}
            className={scene && !guide ? "iso-tag" : "iso-pin"}
            aria-controls={guide ? "task-" + index : undefined}
            aria-label={label}
            {...bindings(index)}
          >
            {scene && !guide ? parts[index] : (index + 1).toLocaleString(fa ? "fa-IR" : "en")}
            {scene && !guide && pinned === index ? <Pin aria-hidden /> : null}
          </button>
        ))}
      </IsoPicture>
      {!scene && (
        <>
          <button
            type="button"
            className="scene-expand"
            aria-label={t("expandScene")}
            aria-haspopup="dialog"
            title={t("expandScene")}
            onClick={() => {
              setExpanded(true);
              dialog.current?.showModal();
            }}
          >
            <Maximize2 size={17} aria-hidden />
          </button>
          <dialog ref={dialog} className="scene-viewer" aria-label={t("topic")} onClose={() => setExpanded(false)}>
            <header>
              <h2>{t("topic")}</h2>
              <button type="button" aria-label={t("closeScene")} onClick={() => dialog.current?.close()}>
                <X size={19} aria-hidden />
              </button>
            </header>
            {expanded && <ProductScene view={section} scene={controller ?? localScene} collection={collection} />}
            <footer aria-live="polite">
              <strong>{active === null ? t("guide") : labels[active]}</strong>
              <p>
                {active === null
                  ? t("description")
                  : collection
                    ? chapters[active]?.[fa ? 4 : 3]
                    : [t("step0.description"), t("step1.description"), t("step2.description")][active]}
              </p>
            </footer>
          </dialog>
        </>
      )}
      {active !== null && (
        <span className="scene-caption" aria-hidden>
          {pinned === active && <Pin size={14} />}
          {labels[active]}
        </span>
      )}
    </div>
  );
}

// The page header stays server-renderable. A pin keeps the chosen guide available
// while the pointer moves from the illustration to the link.
const chapters = [
  [
    "referable-jobs",
    "Open roles",
    "موقعیت‌ها",
    "Check that the role accepts referrals under the selected program.",
    "بررسی کنید که موقعیت شغلی در برنامهٔ انتخابی پذیرای معرفی باشد.",
  ],
  [
    "review-queue",
    "Review",
    "بررسی",
    "Filter by reviewer and possible duplicate to resolve competing referrals.",
    "با فیلتر مسئول بررسی و موارد تکراری، معرفی‌های هم‌پوشان را پیدا کنید.",
  ],
  [
    "reward-triage",
    "Rewards",
    "پاداش‌ها",
    "Review eligibility and holds before sending a reward for approval.",
    "پیش از درخواست تأیید پاداش، موعد و علت توقف را بررسی کنید.",
  ],
] as const;

/** Navigation only. Core requires a separate review before an AI workflow can run. */
export function CollectionReview({
  endpoint,
  org,
  locale,
}: {
  endpoint: string | null;
  org?: string | null;
  locale: string;
}) {
  const base = reviewHref(endpoint, org, locale, "moaref_roles");
  if (!base) return null;
  const href = new URL(base);
  href.searchParams.set("guidance", "actions");
  const fa = locale === "fa";
  const hint = fa
    ? "فرصت‌های باز را در هسته ببینید و چک‌لیست معرفی را آماده کنید. اطلاعات معرفی‌ها ارسال نمی‌شود."
    : "Review open roles in Core and prepare a referral checklist. No referral details are sent.";
  return (
    <a className="collection-review" href={href.toString()} target="_blank" rel="noopener noreferrer" title={hint}>
      <Sparkles size={16} aria-hidden />
      {fa ? "دستیار فرصت‌های معرفی" : "Copilot · Find referral roles"}
      <ArrowUpRight size={14} aria-hidden />
      <span className="sr-only">{hint}</span>
    </a>
  );
}

export function CollectionIntro({ children }: { children: ReactNode }) {
  const scene = useScene();
  const fa = useLocale() === "fa";
  const step = chapters[scene.active ?? 1] ?? chapters[0];
  const labels = fa ? "راهنمای تعاملی" : "Interactive guide";
  const route = "/reference/index.html?lang=" + (fa ? "fa" : "en") + "&section=handbook&item=" + step[0];
  return (
    <section className="collection-intro">
      {children}
      <div className="collection-guide">
        <div role="group" aria-label={labels}>
          {chapters.map(([id, en, ir], index) => (
            <button key={id} type="button" {...scene.bindings(index)}>
              {scene.pinned === index ? (
                <Pin size={14} aria-hidden />
              ) : (
                <span aria-hidden>{(index + 1).toLocaleString(fa ? "fa-IR" : "en")}</span>
              )}
              {fa ? ir : en}
            </button>
          ))}
        </div>
        <p aria-live="polite" aria-atomic="true">
          {fa ? step[4] : step[3]}{" "}
          <a href={route} aria-label={(fa ? "راهنمای " : "Guide to ") + (fa ? step[2] : step[1])}>
            {fa ? "راهنما" : "Open guide"} <ArrowLeft size={14} aria-hidden className="ltr:rotate-180" />
          </a>
        </p>
      </div>
      <ProductScene controller={scene} collection />
    </section>
  );
}
