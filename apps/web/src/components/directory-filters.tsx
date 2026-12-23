"use client";

import { Button } from "@resana/ui/button";
import { Input } from "@resana/ui/input";
import { NativeSelect } from "@resana/ui/select";
import { RotateCcw, Search, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState, useTransition } from "react";
import { usePathname, useRouter } from "@/i18n/navigation";

type Choice = { value: string; label: string };
type Field = { name: string; label: string; maxLength?: number; options?: Choice[] };
type Values = Record<string, string>;

/** Submit every pending value together, including text just entered before a status change. */
export function DirectoryFilters({ search, fields }: { search: string; fields: Field[] }) {
  const params = useSearchParams();
  const path = usePathname();
  const router = useRouter();
  const fa = useLocale() === "fa";
  const t = useTranslations("common");
  const controls: Field[] = [{ name: "q", label: search, maxLength: 100 }, ...fields];
  const [draft, setDraft] = useState<Values>(() => Object.fromEntries(params.entries()));
  const [pending, start] = useTransition();
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    const restore = () => {
      if (timer.current) clearTimeout(timer.current);
      setDraft(Object.fromEntries(new URLSearchParams(window.location.search)));
    };
    window.addEventListener("popstate", restore);
    return () => {
      if (timer.current) clearTimeout(timer.current);
      window.removeEventListener("popstate", restore);
    };
  }, []);
  function update(values: Values, delay = false) {
    if (timer.current) clearTimeout(timer.current);
    setDraft(values);
    const submit = () => {
      const query = new URLSearchParams();
      for (const { name } of controls) {
        const value = values[name]?.trim();
        if (value) query.set(name, value);
      }
      start(() => router.replace((query.size ? path + "?" + query : path) as never, { scroll: false }));
    };
    if (delay) timer.current = setTimeout(submit, 400);
    else submit();
  }
  const active = controls.filter(({ name }) => draft[name]?.trim());
  return (
    <form
      method="get"
      role="search"
      aria-label={search}
      aria-busy={pending}
      className="mb-5 flex flex-wrap items-end gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        update(draft);
      }}
    >
      {controls.map(({ name, label, maxLength, options }) => {
        const value = draft[name] ?? "";
        return (
          <label
            key={name}
            className={name === "q" ? "min-w-0 w-full sm:min-w-64 sm:flex-[2]" : "min-w-0 w-full sm:min-w-36 sm:flex-1"}
          >
            <span className="mb-1.5 block text-sm font-medium">{name === "q" ? t("search") : label}</span>
            {options ? (
              <NativeSelect
                name={name}
                aria-label={label}
                value={value}
                onChange={(event) => update({ ...draft, [name]: event.currentTarget.value })}
              >
                <option value="">{label}</option>
                {value && !options.some((option) => option.value === value) ? (
                  <option value={value}>{value}</option>
                ) : null}
                {options.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </NativeSelect>
            ) : (
              <Input
                name={name}
                type={name === "q" ? "search" : "text"}
                value={value}
                maxLength={maxLength}
                aria-label={label}
                autoComplete="off"
                placeholder={name === "q" ? label : fa ? "نام دقیق" : "Exact name"}
                onChange={(event) => update({ ...draft, [name]: event.currentTarget.value }, true)}
              />
            )}
          </label>
        );
      })}
      <Button type="submit" variant="outline">
        <Search aria-hidden />
        {fa ? "اعمال" : "Apply"}
      </Button>
      {active.length > 0 && (
        <div
          className="daily-actions daily-chips w-full"
          role="group"
          aria-label={fa ? "فیلترهای فعال" : "Active filters"}
        >
          {active.map(({ name, label, options }) => {
            const display = options?.find((item) => item.value === draft[name])?.label ?? draft[name];
            const title = (name === "q" ? t("search") : label) + " · " + display;
            return (
              <button
                type="button"
                key={name}
                aria-label={(fa ? "حذف " : "Remove ") + title}
                onClick={() => update({ ...draft, [name]: "" })}
              >
                <bdi className="max-w-60 truncate">{title}</bdi>
                <X size={14} aria-hidden />
              </button>
            );
          })}
          <button type="button" className="daily-reset" onClick={() => update({})}>
            <RotateCcw size={14} aria-hidden />
            {fa ? "حذف همهٔ فیلترها" : "Reset filters"}
          </button>
        </div>
      )}
    </form>
  );
}
