"use client";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { Eye } from "lucide-react";
import { useTranslations } from "next-intl";
import { type ReactNode, useDeferredValue, useState, useSyncExternalStore } from "react";
import { Markdown } from "@/components/markdown";

const subscribeHydration = () => () => undefined;

export function TermsEditor({
  children: [history, editor],
  initialText,
  hasPublished,
}: {
  children: [ReactNode, ReactNode];
  initialText: string;
  hasPublished: boolean;
}) {
  const t = useTranslations("terms");
  const [draft, setDraft] = useState(initialText);
  const preview = useDeferredValue(draft);
  const ready = useSyncExternalStore(
    subscribeHydration,
    () => true,
    () => false,
  );

  return (
    <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-2">
      {hasPublished ? (
        history
      ) : (
        <Card className="order-last min-w-0 xl:order-first">
          <CardHeader>
            <CardTitle icon={<Eye aria-hidden />}>{t("preview")}</CardTitle>
            <CardDescription>{t("previewHint")}</CardDescription>
          </CardHeader>
          <CardContent className="[overflow-wrap:anywhere]">
            {preview.trim() ? <Markdown text={preview} /> : <p className="text-sm text-muted">{t("previewEmpty")}</p>}
          </CardContent>
        </Card>
      )}
      <fieldset
        disabled={!ready}
        aria-busy={!ready || undefined}
        className="min-w-0"
        onInput={(event) => {
          const field = event.target;
          if (!hasPublished && field instanceof HTMLTextAreaElement && field.name === "body_md") setDraft(field.value);
        }}
      >
        {editor}
      </fieldset>
    </div>
  );
}
