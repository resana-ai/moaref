"use client";

import { useTranslations } from "next-intl";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { bulkApprove, bulkConfirm } from "./actions";

/** Bulk approve (approvers) or bulk employment confirmation (HR) for the checked rewards. */
export function RewardsBulk({ id, kind }: { id: string; kind: "approve" | "confirm" }) {
  const t = useTranslations("rewards.bulk");
  return (
    <ActionForm
      id={id}
      action={kind === "approve" ? bulkApprove : bulkConfirm}
      aria-label={t(kind)}
      className="mb-3 flex flex-wrap items-center gap-2 rounded-card border border-line bg-surface-2 p-3"
    >
      <span className="flex-1 text-sm">{t(`${kind}Hint`)}</span>
      <SubmitButton size="sm" variant="product">
        {t(kind)}
      </SubmitButton>
    </ActionForm>
  );
}
