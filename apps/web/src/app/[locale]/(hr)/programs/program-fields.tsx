"use client";

import { useTranslations } from "next-intl";
import { Check, SelectField, TextField, Toggle } from "@/components/fields";
import { RewardNote } from "@/components/reward-note";

export interface ProgramValues {
  name?: string;
  exclusions?: string[];
  ownership_days?: number;
  left_referrer_policy?: string;
  referrer_visibility?: string;
  direct_referral_enabled?: boolean;
  leaderboard_enabled?: boolean;
  panel_exclusion_attested?: boolean;
  link_carry_over?: boolean;
}

/** The program's rules of the game, shared by "create" and "edit". */
export function ProgramFields({ values = {}, create = false }: { values?: ProgramValues; create?: boolean }) {
  const t = useTranslations("programs.form");
  return (
    <div className="flex flex-col gap-4">
      <TextField name="name" label={t("name")} defaultValue={values.name} required maxLength={120} />
      {create ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            name="default_reward_toman"
            label={t("defaultReward")}
            hint={t("defaultRewardHint")}
            inputMode="numeric"
            required
            ltr
          />
          <TextField
            name="default_probation_days"
            label={t("probationDays")}
            hint={t("probationHint")}
            inputMode="numeric"
            defaultValue="90"
            ltr
          />
          <RewardNote name="default_reward_toman" />
        </div>
      ) : null}
      <div className="grid gap-4 sm:grid-cols-3">
        <TextField
          name="ownership_days"
          label={t("ownershipDays")}
          hint={t("ownershipHint")}
          inputMode="numeric"
          defaultValue={String(values.ownership_days ?? 365)}
          ltr
        />
        <SelectField
          name="referrer_visibility"
          label={t("visibility")}
          defaultValue={values.referrer_visibility ?? "hr_only"}
          options={[
            { value: "hr_only", label: t("hrOnly") },
            { value: "hiring_team", label: t("hiringTeam") },
          ]}
        />
        <SelectField
          name="left_referrer_policy"
          label={t("leftPolicy")}
          defaultValue={values.left_referrer_policy ?? "hr_decides"}
          options={[
            { value: "hr_decides", label: t("hrDecides") },
            { value: "pay", label: t("pay") },
            { value: "void", label: t("voidPolicy") },
          ]}
        />
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">{t("exclusions")}</legend>
        <Check
          name="exclusions"
          value="job_recruiter"
          label={t("excludeRecruiter")}
          defaultChecked={values.exclusions?.includes("job_recruiter") ?? true}
        />
        <Check
          name="exclusions"
          value="hiring_manager"
          label={t("excludeManager")}
          defaultChecked={values.exclusions?.includes("hiring_manager") ?? true}
        />
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        <Toggle
          name="direct_referral_enabled"
          label={t("direct")}
          description={t("directHint")}
          defaultChecked={values.direct_referral_enabled ?? true}
        />
        <Toggle
          name="leaderboard_enabled"
          label={t("leaderboard")}
          description={t("leaderboardHint")}
          defaultChecked={values.leaderboard_enabled ?? false}
        />
        <Toggle
          name="panel_exclusion_attested"
          label={t("attested")}
          description={t("attestedHint")}
          defaultChecked={values.panel_exclusion_attested ?? false}
        />
        <Toggle
          name="link_carry_over"
          label={t("carryOver")}
          description={t("carryOverHint")}
          defaultChecked={values.link_carry_over ?? true}
        />
      </div>
    </div>
  );
}
