"use client";

import { Button } from "@resana/ui/button";
import { NativeSelect } from "@resana/ui/select";
import { RefreshCcw } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { useFormStatus } from "react-dom";
import { useRouter } from "@/i18n/navigation";
import type { FormAction } from "@/lib/action-result";
import { ActionForm, SubmitButton } from "./action-form";

type Suggestion = {
  id: string;
  title: string;
  source: string;
  department?: string | null;
  city?: string | null;
  version: number;
};
type Props = {
  programs: { id: string; name: string }[];
  suggestions: Suggestion[];
  action: FormAction;
};

function Selection({
  programs,
  suggestions,
  selected,
  toggle,
  program,
  setProgram,
  stale,
}: Omit<Props, "action"> & {
  selected: string[];
  toggle: (id: string) => void;
  program: string;
  setProgram: (id: string) => void;
  stale: boolean;
}) {
  const t = useTranslations("jobs");
  const locale = useLocale();
  const { pending } = useFormStatus();
  const router = useRouter();
  const source = suggestions.find((s) => selected.includes(s.id))?.source;
  const sourceLabel = (id: string) => (id === "core" || id === "fori" || id === "kadr" ? t(`sources.${id}`) : id);
  return (
    <>
      <fieldset className="flex min-w-0 flex-col gap-3" disabled={pending || stale}>
        <legend className="sr-only">{t("suggestions")}</legend>
        <label className="flex flex-col gap-1 text-sm font-medium">
          {t("suggestionProgram")}
          <NativeSelect name="program_id" value={program} required onChange={(e) => setProgram(e.currentTarget.value)}>
            <option value="">{t("suggestionChoose")}</option>
            {programs.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </NativeSelect>
        </label>
        <input type="hidden" name="source" value={source ?? ""} />
        <ul className="divide-y divide-border">
          {suggestions.map((item) => {
            const checked = selected.includes(item.id);
            const blocked = !!source && item.source !== source;
            return (
              <li key={item.id}>
                <label
                  className={`flex min-h-12 items-start gap-3 py-3 text-sm ${blocked ? "opacity-60" : "cursor-pointer"}`}
                >
                  <input
                    type="checkbox"
                    name="suggestion_ids"
                    value={item.id}
                    checked={checked}
                    onChange={() => toggle(item.id)}
                    disabled={blocked}
                    className="mt-0.5 size-5 shrink-0 accent-[var(--product)]"
                  />
                  {checked ? <input type="hidden" name={`revision_${item.id}`} value={item.version} /> : null}
                  <span className="flex min-w-0 flex-1 flex-col gap-1 wrap-anywhere">
                    <bdi className="font-medium">{item.title}</bdi>
                    <span className="text-muted">
                      {[sourceLabel(item.source), item.department, item.city].filter(Boolean).join(" · ")}
                    </span>
                  </span>
                </label>
              </li>
            );
          })}
        </ul>
      </fieldset>
      {stale ? (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <p>{t("suggestionChanged")}</p>
          <Button variant="outline" type="button" onClick={() => router.refresh()}>
            <RefreshCcw />
            {t("suggestionRefresh")}
          </Button>
        </div>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span role="status" className="text-sm text-muted">
            {t("suggestionCount", { count: selected.length.toLocaleString(locale) })}
          </span>
          <SubmitButton disabled={!program || !selected.length}>{t("importSelected")}</SubmitButton>
        </div>
      )}
    </>
  );
}

export function SuggestionChoice({ programs, suggestions, action }: Props) {
  const t = useTranslations("jobs");
  const [program, setProgram] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [stale, setStale] = useState(false);
  if (!programs.length) return <p className="text-sm text-muted">{t("suggestionNoProgram")}</p>;
  return (
    <ActionForm
      action={async (form) => {
        const result = await action(form);
        if (!result.ok && (result.error.status === 409 || result.error.status === 404)) setStale(true);
        return result;
      }}
      aria-label={t("suggestions")}
      className="flex flex-col gap-4"
      onSuccess={() => setSelected([])}
    >
      <Selection
        programs={programs}
        suggestions={suggestions}
        selected={selected}
        program={program}
        setProgram={setProgram}
        stale={stale}
        toggle={(id) => setSelected((old) => (old.includes(id) ? old.filter((v) => v !== id) : [...old, id]))}
      />
    </ActionForm>
  );
}
