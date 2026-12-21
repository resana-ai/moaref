"use client";

import { Input } from "@resana/ui/input";
import { NativeSelect } from "@resana/ui/select";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { bulkMembers } from "./actions";

export const MEMBERS_FORM = "bulk-members";

export function MembersBulkBar() {
  const t = useTranslations("members.bulk");
  const [action, setAction] = useState("resend_invite");
  return (
    <ActionForm
      id={MEMBERS_FORM}
      action={bulkMembers}
      aria-label={t("label")}
      className="mb-3 flex flex-wrap items-center gap-2 rounded-card border border-line bg-surface-2 p-3"
    >
      <span className="text-sm font-medium">{t("label")}</span>
      <NativeSelect name="action" aria-label={t("action")} value={action} onChange={(e) => setAction(e.target.value)}>
        <option value="resend_invite">{t("resend")}</option>
        <option value="set_department">{t("department")}</option>
        <option value="deactivate">{t("deactivate")}</option>
      </NativeSelect>
      {action === "set_department" ? (
        <Input
          name="department"
          required
          aria-label={t("departmentName")}
          placeholder={t("departmentName")}
          className="w-48"
        />
      ) : null}
      <SubmitButton size="sm" variant="product">
        {t("apply")}
      </SubmitButton>
    </ActionForm>
  );
}
