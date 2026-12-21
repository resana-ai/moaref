"use client";

import { NativeSelect } from "@resana/ui/select";
import { useTranslations } from "next-intl";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { bulkJobs } from "./actions";

export const JOBS_FORM = "bulk-jobs";

export function JobsBulkBar() {
  const t = useTranslations("jobs.bulk");
  return (
    <ActionForm
      id={JOBS_FORM}
      action={bulkJobs}
      aria-label={t("label")}
      className="mb-3 flex flex-wrap items-center gap-2 rounded-card border border-line bg-surface-2 p-3"
    >
      <span className="text-sm font-medium">{t("label")}</span>
      <NativeSelect name="action" aria-label={t("action")} defaultValue="pause">
        <option value="open">{t("open")}</option>
        <option value="pause">{t("pause")}</option>
        <option value="close">{t("close")}</option>
      </NativeSelect>
      <SubmitButton size="sm" variant="product">
        {t("apply")}
      </SubmitButton>
    </ActionForm>
  );
}
