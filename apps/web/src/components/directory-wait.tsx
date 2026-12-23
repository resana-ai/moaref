"use client";

import { Button } from "@resana/ui/button";
import { Clock, RefreshCw } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, useTransition } from "react";
import { useRouter } from "@/i18n/navigation";

export function DirectoryWait({ seconds }: { seconds: number }) {
  const router = useRouter();
  const locale = useLocale();
  const t = useTranslations("jobs.readLimit");
  const [remaining, setRemaining] = useState(seconds);
  const [pending, start] = useTransition();

  useEffect(() => {
    const end = performance.now() + seconds * 1_000;
    const timer = setInterval(() => {
      const left = Math.max(0, Math.ceil((end - performance.now()) / 1_000));
      setRemaining(left);
      if (!left) clearInterval(timer);
    }, 500);
    return () => clearInterval(timer);
  }, [seconds]);

  return (
    <section className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-line bg-surface p-4">
      <div className="min-w-0 flex-1 basis-64 space-y-1 text-sm">
        <h2 className="flex items-center gap-2 font-semibold">
          <Clock aria-hidden className="size-4 shrink-0" />
          {t("title")}
        </h2>
        <p className="text-muted">{t("kept")}</p>
        <p role="timer" className="tabular-nums">
          {remaining ? t("wait", { seconds: locale === "fa" ? remaining.toLocaleString(locale) : remaining }) : null}
        </p>
        <span role="status">{remaining === 0 ? t(pending ? "loading" : "ready") : null}</span>
      </div>
      <Button
        type="button"
        className="min-h-11"
        disabled={pending || remaining > 0}
        onClick={() => start(() => router.refresh())}
      >
        <RefreshCw aria-hidden className="size-4" />
        {t("retry")}
      </Button>
    </section>
  );
}
