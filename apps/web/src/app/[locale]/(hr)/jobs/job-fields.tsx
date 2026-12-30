"use client";

import { useTranslations } from "next-intl";
import type { ReactNode } from "react";
import { SelectField, TextareaField, TextField, Toggle } from "@/components/fields";
import { RewardNote } from "@/components/reward-note";

export interface JobValues {
  title?: string;
  department?: string | null;
  city?: string | null;
  remote?: boolean;
  employment_type?: string;
  summary?: string | null;
  details_url?: string | null;
  resume_required?: boolean;
}

const TYPES = ["full_time", "part_time", "contract", "internship", "remote"] as const;

/** A referable job as employees and candidates see it (no salary, no internal notes). */
export function JobFields({
  values = {},
  programs,
  draft,
}: {
  values?: JobValues;
  /** "Draft with AI" for the summary, when the server says AI is there. */
  draft?: ReactNode;
  /** Only when creating: which program the job belongs to. */
  programs?: { id: string; name: string }[];
}) {
  const t = useTranslations("jobs.form");
  return (
    <div className="flex flex-col gap-4">
      {programs ? (
        <SelectField
          name="program_id"
          label={t("program")}
          required
          options={programs.map((p) => ({ value: p.id, label: p.name }))}
        />
      ) : null}
      <TextField name="title" label={t("title")} defaultValue={values.title} required minLength={2} maxLength={120} />
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,13rem),1fr))] gap-4">
        <TextField name="department" label={t("department")} defaultValue={values.department ?? ""} optional />
        <TextField name="city" label={t("city")} defaultValue={values.city ?? ""} optional />
      </div>
      <SelectField
        name="employment_type"
        label={t("type")}
        defaultValue={values.employment_type ?? "full_time"}
        options={TYPES.map((v) => ({ value: v, label: t(`types.${v}`) }))}
      />
      <TextareaField
        name="summary"
        label={t("summary")}
        hint={t("summaryHint")}
        defaultValue={values.summary ?? ""}
        rows={3}
        optional
        maxLength={600}
      />
      {draft}
      <TextField
        name="details_url"
        label={t("detailsUrl")}
        defaultValue={values.details_url ?? ""}
        type="url"
        optional
        ltr
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <Toggle name="remote" label={t("remote")} defaultChecked={values.remote ?? false} />
        <Toggle
          name="resume_required"
          label={t("resumeRequired")}
          description={t("resumeHint")}
          defaultChecked={values.resume_required ?? false}
        />
      </div>
      {programs ? (
        <>
          <TextField
            name="custom_reward_toman"
            label={t("customReward")}
            hint={t("customRewardHint")}
            inputMode="numeric"
            optional
            ltr
          />
          <RewardNote name="custom_reward_toman" />
          <Toggle name="open_now" label={t("openNow")} description={t("openNowHint")} defaultChecked />
        </>
      ) : null}
    </div>
  );
}
