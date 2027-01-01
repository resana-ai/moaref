"use client";

import { CheckboxField } from "@resana/ui/checkbox";
import { Input } from "@resana/ui/input";
import { useTranslations } from "next-intl";
import { type ReactNode, useState } from "react";
import { Check, DateField, SelectField, TextField, TextareaField } from "@/components/fields";
import { RewardNote } from "@/components/reward-note";

/** What the API takes for one campaign. */
const MOST = 200;

/** A campaign boosts the reward of some jobs for a while: a multiplier or a fixed bonus, never both. */
export function CampaignFields({
  programs,
  jobs,
  signs,
}: {
  signs: Record<"bale" | "telegram" | "in_app" | "email", ReactNode>;
  programs: { id: string; name: string }[];
  jobs: { id: string; title: string; program_id: string }[];
}) {
  const t = useTranslations("campaigns.form");
  const [program, setProgram] = useState(programs[0]?.id ?? "");
  const [boost, setBoost] = useState("multiplier");
  const [multiplier, setMultiplier] = useState("2");
  const [bonus, setBonus] = useState("");
  const [words, setWords] = useState("");
  const [choices, setChoices] = useState<Record<string, boolean>>({});
  const mine = jobs.filter((j) => j.program_id === program);
  const selectAll = mine.length <= MOST;
  const fits = (title: string) => title.toLocaleLowerCase().includes(words.trim().toLocaleLowerCase());
  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          name="program_id"
          label={t("program")}
          value={program}
          onChange={(e) => {
            setProgram(e.target.value);
            setWords("");
          }}
          options={programs.map((p) => ({ value: p.id, label: p.name }))}
        />
        <TextField name="name" label={t("name")} required maxLength={80} />
      </div>
      <fieldset className="flex max-h-64 flex-col gap-2 overflow-y-auto rounded-control border border-line p-3">
        <legend className="px-1 text-sm font-medium">{t("jobs")}</legend>
        {mine.length > 10 ? (
          <Input
            type="search"
            value={words}
            onChange={(e) => setWords(e.target.value)}
            aria-label={t("findJob")}
            placeholder={t("findJob")}
          />
        ) : null}
        {!selectAll ? <p className="text-xs text-warning-fg">{t("tooMany", { most: MOST })}</p> : null}
        {mine.map((j) => (
          <CheckboxField
            key={j.id}
            name="job_ids"
            value={j.id}
            label={j.title}
            checked={choices[j.id] ?? selectAll}
            onCheckedChange={(checked) => setChoices((previous) => ({ ...previous, [j.id]: checked === true }))}
            className={fits(j.title) ? undefined : "hidden"}
          />
        ))}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-3">
        <SelectField
          name="boost"
          label={t("boost")}
          value={boost}
          onChange={(e) => setBoost(e.target.value)}
          options={[
            { value: "multiplier", label: t("multiplier") },
            { value: "bonus", label: t("bonus") },
          ]}
        />
        {boost === "multiplier" ? (
          <TextField
            name="multiplier"
            label={t("multiplierValue")}
            value={multiplier}
            onChange={(e) => setMultiplier(e.target.value)}
            inputMode="decimal"
            required
            ltr
          />
        ) : (
          <TextField
            name="bonus_toman"
            label={t("bonusValue")}
            value={bonus}
            onChange={(e) => setBonus(e.target.value)}
            inputMode="decimal"
            required
            ltr
          />
        )}
      </div>
      {boost === "bonus" ? <RewardNote name="bonus_toman" /> : null}
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField name="starts_on" label={t("starts")} required />
        <DateField name="ends_on" label={t("ends")} required />
      </div>
      <TextareaField
        name="announcement"
        label={t("announcement")}
        hint={t("announcementHint")}
        rows={3}
        optional
        maxLength={500}
      />
      <fieldset className="flex flex-wrap gap-4">
        <legend className="mb-1 w-full text-sm font-medium">{t("channels")}</legend>
        {(["bale", "telegram", "in_app", "email"] as const).map((c) => (
          <Check
            key={c}
            name="channels"
            value={c}
            label={
              <span className="inline-flex items-center gap-2">
                {signs[c]}
                {t(`channel.${c}`)}
              </span>
            }
            defaultChecked={c !== "email"}
          />
        ))}
      </fieldset>
    </div>
  );
}
