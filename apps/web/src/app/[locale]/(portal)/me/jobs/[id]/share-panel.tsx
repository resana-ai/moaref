"use client";

import { type ReactNode } from "react";
import { Button } from "@resana/ui/button";
import { CopyButton } from "@resana/ui/copy-button";
import { Download, Send } from "lucide-react";
import { useTranslations } from "next-intl";

/** Share buttons that open each messenger with the ready text; `?s=` only counts the channel. */
export function SharePanel({
  url,
  text,
  intents,
  cards,
  logos,
}: {
  url: string;
  text: string;
  intents: Record<string, string>;
  cards: { square?: string; story?: string };
  /** Drawn on the server, so the phone does not load every logo. */
  logos: { bale: ReactNode; telegram: ReactNode; whatsapp: ReactNode };
}) {
  const t = useTranslations("portal.share");
  const open = (channel: string) => {
    const target = intents[channel];
    if (target) window.open(target, "_blank", "noopener");
  };
  const native = async () => {
    if (navigator.share) {
      await navigator.share({ title: t("nativeTitle"), text, url }).catch(() => undefined);
    }
  };
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2 rounded-control border border-line bg-surface-2 p-2 ps-3">
        <code dir="ltr" className="min-w-0 flex-1 truncate text-sm">
          {url}
        </code>
        <CopyButton text={url} size="sm" label={t("copyLink")} />
      </div>
      <div className="grid grid-cols-3 gap-2">
        <Button variant="outline" onClick={() => open("bale")}>
          {logos.bale}
          {t("bale")}
        </Button>
        <Button variant="outline" onClick={() => open("telegram")}>
          {logos.telegram}
          {t("telegram")}
        </Button>
        <Button variant="outline" onClick={() => open("whatsapp")}>
          {logos.whatsapp}
          {t("whatsapp")}
        </Button>
      </div>
      <div className="flex flex-wrap gap-2">
        <CopyButton text={text} label={t("copyText")} variant="secondary" />
        <Button variant="ghost" onClick={() => void native()}>
          <Send /> {t("more")}
        </Button>
      </div>
      {cards.square || cards.story ? (
        <div className="grid grid-cols-2 gap-3">
          {cards.square ? (
            <a href={cards.square} download className="group flex flex-col gap-1.5 text-sm">
              {/* eslint-disable-next-line @next/next/no-img-element -- generated card from moaref-share */}
              <img
                src={cards.square}
                alt={t("squareAlt")}
                width={540}
                height={540}
                loading="lazy"
                className="rounded-card border border-line"
              />
              <span className="inline-flex items-center gap-1 text-accent">
                <Download className="size-4" aria-hidden /> {t("square")}
              </span>
            </a>
          ) : null}
          {cards.story ? (
            <a href={cards.story} download className="group flex flex-col gap-1.5 text-sm">
              {/* eslint-disable-next-line @next/next/no-img-element -- generated card from moaref-share */}
              <img
                src={cards.story}
                alt={t("storyAlt")}
                width={540}
                height={960}
                loading="lazy"
                className="max-h-72 w-auto rounded-card border border-line object-contain"
              />
              <span className="inline-flex items-center gap-1 text-accent">
                <Download className="size-4" aria-hidden /> {t("story")}
              </span>
            </a>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
