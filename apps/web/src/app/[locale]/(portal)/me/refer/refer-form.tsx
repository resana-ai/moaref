"use client";

import { Alert } from "@resana/ui/alert";
import { Button } from "@resana/ui/button";
import { CalendarClock, Link2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { PickField, SelectField, TextareaField, TextField } from "@/components/fields";
import { AppLink } from "@/components/app-link";
import { findReferableJobs } from "@/lib/pickers";
import { referDirectly } from "../actions";

const RELATIONSHIPS = ["former_colleague", "friend", "classmate", "family", "acquaintance", "other"] as const;

/**
 * Direct referral: your friend gets one SMS with a link to confirm; nothing is recorded about them
 * until they do. Family relationships are fine to declare — they only change who can interview.
 */
export function ReferForm({ remaining }: { remaining: number }) {
  const t = useTranslations("portal.refer");
  const relation = useTranslations("status.relationship");
  const [sent, setSent] = useState<string | null>(null);
  if (sent) {
    return (
      <Alert tone="success" title={t("sentTitle")}>
        <p className="mb-3">{t("sentBody", { name: sent })}</p>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={() => setSent(null)}>
            <CalendarClock aria-hidden />
            {t("another")}
          </Button>
          <Button asChild size="sm" variant="ghost">
            <AppLink href="/me/referrals">
              <Link2 aria-hidden />
              {t("myReferrals")}
            </AppLink>
          </Button>
        </div>
      </Alert>
    );
  }
  return (
    <ActionForm
      action={referDirectly}
      onSuccess={(result) =>
        setSent(String((result.data?.candidate as { display_name?: string } | undefined)?.display_name ?? ""))
      }
      className="flex flex-col gap-4"
    >
      <PickField name="job_id" label={t("job")} placeholder={t("chooseJob")} search={findReferableJobs} required />
      <TextField name="name" label={t("name")} autoComplete="off" required maxLength={80} />
      <TextField
        name="mobile"
        label={t("mobile")}
        hint={t("mobileHint")}
        inputMode="tel"
        placeholder="0912 345 6789"
        autoComplete="off"
        required
        ltr
      />
      <SelectField
        name="relationship"
        label={t("relationship")}
        hint={t("relationshipHint")}
        required
        options={RELATIONSHIPS.map((r) => ({ value: r, label: relation(r) }))}
      />
      <TextareaField
        name="endorsement"
        label={t("endorsement")}
        hint={t("endorsementHint")}
        rows={3}
        optional
        maxLength={500}
      />
      <p className="text-xs text-muted">{t("privacy")}</p>
      <SubmitButton block disabled={remaining <= 0}>
        {t("send")}
      </SubmitButton>
    </ActionForm>
  );
}
