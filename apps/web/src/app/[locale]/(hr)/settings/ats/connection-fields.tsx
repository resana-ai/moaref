"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { Check, SelectField, TextField } from "@/components/fields";

const KINDS = ["email", "webhook", "csv", "kadr", "core", "none"] as const;

/** Where confirmed referrals go: the internal board, an inbox, a webhook, a periodic CSV, Kadr or Core. */
export function ConnectionFields() {
  const t = useTranslations("settings.ats");
  const [kind, setKind] = useState<string>("email");
  return (
    <div className="flex flex-col gap-4">
      <TextField name="name" label={t("name")} required maxLength={80} />
      <SelectField
        name="kind"
        label={t("kind")}
        value={kind}
        onChange={(e) => setKind(e.target.value)}
        options={KINDS.map((k) => ({ value: k, label: t(`kinds.${k}`) }))}
      />
      {kind === "email" ? <TextField name="email_to" label={t("emailTo")} type="email" required ltr /> : null}
      {kind === "webhook" ? (
        <TextField name="endpoint" label={t("endpoint")} hint={t("endpointHint")} type="url" required ltr />
      ) : null}
      {kind === "csv" ? (
        <SelectField
          name="schedule"
          label={t("schedule")}
          options={[
            { value: "daily", label: t("daily") },
            { value: "weekly", label: t("weekly") },
          ]}
        />
      ) : null}
      <Check name="make_default" label={t("makeDefault")} />
    </div>
  );
}
