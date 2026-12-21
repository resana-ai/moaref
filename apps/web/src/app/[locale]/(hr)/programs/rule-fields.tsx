"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { SelectField, TextField, Toggle } from "@/components/fields";
import { RewardNote } from "@/components/reward-note";

/** A reward rule: default, per department, or per job (the most specific one wins). */
export function RuleFields({ jobs }: { jobs: { id: string; title: string }[] }) {
  const t = useTranslations("programs.rules");
  const [scope, setScope] = useState("default");
  return (
    <div className="flex flex-col gap-4">
      <SelectField
        name="scope"
        label={t("scope")}
        value={scope}
        onChange={(event) => setScope(event.target.value)}
        options={[
          { value: "default", label: t("scopes.default") },
          { value: "department", label: t("scopes.department") },
          { value: "job", label: t("scopes.job") },
        ]}
      />
      {scope === "department" ? <TextField name="department" label={t("department")} required /> : null}
      {scope === "job" ? (
        <SelectField
          name="job_id"
          label={t("job")}
          required
          options={jobs.map((j) => ({ value: j.id, label: j.title }))}
        />
      ) : null}
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField name="amount_toman" label={t("amount")} inputMode="numeric" required ltr />
        <TextField name="default_probation_days" label={t("probationDays")} inputMode="numeric" defaultValue="90" ltr />
      </div>
      <RewardNote name="amount_toman" />
      <Toggle name="requires_probation" label={t("requiresProbation")} defaultChecked />
      <Toggle name="both_employed_required" label={t("bothEmployed")} defaultChecked />
      <fieldset className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <legend className="col-span-full mb-1 text-sm font-medium">{t("points")}</legend>
        <TextField name="points_confirmed" label={t("pointsConfirmed")} inputMode="numeric" defaultValue="1" ltr />
        <TextField name="points_interview" label={t("pointsInterview")} inputMode="numeric" defaultValue="3" ltr />
        <TextField name="points_hired" label={t("pointsHired")} inputMode="numeric" defaultValue="10" ltr />
        <TextField name="points_passed" label={t("pointsPassed")} inputMode="numeric" defaultValue="5" ltr />
      </fieldset>
    </div>
  );
}
