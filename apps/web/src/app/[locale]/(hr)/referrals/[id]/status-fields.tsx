"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { DateField, SelectField, TextareaField } from "@/components/fields";

const TARGETS = ["in_review", "interviewing", "offer", "hired", "not_selected"] as const;

/** Status, plus the reason a rejection needs or the hire date (and contract probation) a hire needs. */
export function StatusFields({ current }: { current: string }) {
  const t = useTranslations("referral.statusDialog");
  const status = useTranslations("status.referral");
  const options = TARGETS.filter((s) => s !== current);
  const [target, setTarget] = useState<string>(options[0] ?? "in_review");
  return (
    <>
      <SelectField
        name="status"
        label={t("to")}
        value={target}
        onChange={(event) => setTarget(event.target.value)}
        options={options.map((s) => ({ value: s, label: status(s) }))}
      />
      {target === "hired" ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <DateField name="hire_date" label={t("hireDate")} required />
          <DateField name="probation_end" label={t("probationEnd")} hint={t("probationHint")} optional />
        </div>
      ) : null}
      <TextareaField
        name="reason"
        label={t("reason")}
        hint={target === "not_selected" ? t("reasonPrivate") : undefined}
        required={target === "not_selected"}
        optional={target !== "not_selected"}
        rows={3}
      />
    </>
  );
}
