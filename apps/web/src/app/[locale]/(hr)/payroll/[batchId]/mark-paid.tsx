"use client";

import { useTranslations } from "next-intl";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { markPaid } from "../actions";

/** "Paid in this month's payslips"; ticked rows (not paid this time) go back to approved. */
export function MarkPaid({ batchId }: { batchId: string }) {
  const t = useTranslations("payroll");
  return (
    <ActionForm
      id="mark-paid"
      action={markPaid}
      className="mt-4 flex flex-wrap items-center gap-3 rounded-card border border-line bg-surface-2 p-4"
    >
      <input type="hidden" name="batch_id" value={batchId} />
      <p className="flex-1 text-sm">{t("markPaidHint")}</p>
      <SubmitButton>{t("markPaid")}</SubmitButton>
    </ActionForm>
  );
}
