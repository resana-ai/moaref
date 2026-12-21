"use client";

import { Input } from "@resana/ui/input";
import { NativeSelect } from "@resana/ui/select";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { bulkReferrals } from "./actions";

export const BULK_FORM = "bulk-referrals";

/** Bulk change on the checked rows (up to 100): status, or re-sending candidate invitations. */
export function BulkBar() {
  const t = useTranslations("referrals.bulk");
  const status = useTranslations("status.referral");
  const [action, setAction] = useState("status");
  const [target, setTarget] = useState("in_review");
  return (
    <ActionForm
      id={BULK_FORM}
      action={bulkReferrals}
      aria-label={t("label")}
      className="mb-3 grid min-w-0 grid-cols-1 items-center gap-2 rounded-card border border-line bg-surface-2 p-3 max-sm:[&_select]:min-h-11 max-sm:[&_button]:min-h-11 sm:flex sm:flex-wrap"
    >
      <span className="text-sm font-medium">{t("label")}</span>
      <NativeSelect name="action" aria-label={t("action")} value={action} onChange={(e) => setAction(e.target.value)}>
        <option value="status">{t("changeStatus")}</option>
        <option value="resend">{t("resend")}</option>
      </NativeSelect>
      {action === "status" ? (
        <>
          <NativeSelect name="status" aria-label={t("to")} value={target} onChange={(e) => setTarget(e.target.value)}>
            {(["in_review", "interviewing", "not_selected"] as const).map((s) => (
              <option key={s} value={s}>
                {status(s)}
              </option>
            ))}
          </NativeSelect>
          {target === "not_selected" ? (
            <Input name="reason" required aria-label={t("reason")} placeholder={t("reason")} className="w-64" />
          ) : null}
        </>
      ) : null}
      <SubmitButton size="sm" variant="product">
        {t("apply")}
      </SubmitButton>
    </ActionForm>
  );
}
