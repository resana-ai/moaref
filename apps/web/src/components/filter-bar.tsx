"use client";

import { Button } from "@resana/ui/button";
import { Input } from "@resana/ui/input";
import { NativeSelect } from "@resana/ui/select";
import { RotateCcw, Search, SlidersHorizontal, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useId, useLayoutEffect, useRef, useState, useTransition } from "react";
import { usePathname, useRouter } from "@/i18n/navigation";

export interface FilterSelect {
  name: string;
  label: string;
  options: { value: string; label: string }[];
}

/**
 * Search box + selects bound to the URL (`?q=…&status=…`), so filters survive reloads, can be
 * shared as links, and the server component re-renders the list. Changing a filter drops the cursor.
 */
export function FilterBar({ search, selects = [] }: { search?: string; selects?: FilterSelect[] }) {
  const t = useTranslations("common");
  const fa = useLocale() === "fa";
  const params = useSearchParams();
  const pathname = usePathname();
  const [expanded, setExpanded] = useState(false);
  const controls = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const collapse = selects.length > 3;
  const router = useRouter();
  const [pending, start] = useTransition();
  const source = params.toString();
  const [edit, setEdit] = useState<{ source: string; text: string; sent: string[] } | null>(null);
  const timer = useRef<number | undefined>(undefined);

  // A completed replace may belong to an earlier keystroke. Only an unrelated
  // URL (including a changed cursor) should discard more recent input.
  if (edit && edit.source !== source) {
    const index = edit.sent.lastIndexOf(source);
    setEdit(index < 0 ? null : { source, text: edit.text, sent: edit.sent.slice(index + 1) });
  }
  const target = pending ? edit?.sent.at(-1) : undefined;
  const filters = target === undefined ? params : new URLSearchParams(target);
  const q = edit?.text ?? params.get("q") ?? "";

  useLayoutEffect(() => {
    if (!edit) window.clearTimeout(timer.current);
  }, [edit]);

  useLayoutEffect(() => {
    const restore = () => {
      window.clearTimeout(timer.current);
      setEdit(null);
    };
    window.addEventListener("popstate", restore);
    return () => {
      window.removeEventListener("popstate", restore);
      // Activity keeps state when leaving the directory, even on a same-URL return.
      restore();
    };
  }, []);

  function push(changes: Record<string, string>) {
    window.clearTimeout(timer.current);
    const next = new URLSearchParams(filters.toString());
    if (search !== undefined && !("q" in changes)) changes.q = q;
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    next.delete("cursor");
    const query = next.toString();
    setEdit((previous) => ({
      source: previous?.source ?? source,
      text: next.get("q") ?? "",
      sent: [...(previous?.sent ?? []), query],
    }));
    start(() => router.replace(`${pathname}${query ? `?${query}` : ""}` as never, { scroll: false }));
  }

  // Only user input schedules a search. Resuming an effect must never rewrite history.
  function typeSearch(text: string) {
    window.clearTimeout(timer.current);
    setEdit({ source, text, sent: edit?.sent ?? [] });
    if (text !== (filters.get("q") ?? "")) {
      timer.current = window.setTimeout(() => push({ q: text }), 350);
    }
  }

  const keys = [...selects.map((select) => select.name), ...(search !== undefined ? ["q"] : [])];
  const active = keys.filter((key) => filters.get(key));

  return (
    <div role="search" aria-busy={pending} className="mb-4 flex flex-wrap items-center gap-2">
      {search !== undefined ? (
        <div className="relative min-w-40 flex-1">
          <Search
            aria-hidden
            className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted"
          />
          <Input
            type="search"
            value={q}
            onChange={(event) => typeSearch(event.target.value)}
            placeholder={search}
            aria-label={search || t("search")}
            className="h-11 ps-9"
          />
        </div>
      ) : null}
      {collapse && (
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          ref={trigger}
          aria-expanded={expanded}
          aria-controls={controls}
          onClick={() => setExpanded((value) => !value)}
        >
          <SlidersHorizontal aria-hidden />
          {fa ? "فیلترها" : "Filters"}
        </Button>
      )}
      {selects.length > 0 && (
        <div
          id={controls}
          hidden={collapse && !expanded}
          className="grid w-full min-w-0 grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-[repeat(auto-fit,minmax(14rem,1fr))]"
          onKeyDown={(e) => {
            if (e.key === "Escape" && collapse) {
              e.preventDefault();
              setExpanded(false);
              trigger.current?.focus();
            }
          }}
        >
          {selects.map((select) => (
            <NativeSelect
              key={select.name}
              aria-label={select.label}
              value={filters.get(select.name) ?? ""}
              onChange={(event) => push({ [select.name]: event.target.value })}
              className="h-11 min-w-0"
            >
              <option value="">{select.label}</option>
              {select.options.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </NativeSelect>
          ))}
        </div>
      )}
      {active.length > 0 && (
        <div
          className="daily-actions daily-chips w-full"
          role="group"
          aria-label={fa ? "فیلترهای فعال" : "Active filters"}
        >
          {active.map((key) => {
            const value = filters.get(key);
            const label =
              selects.find((item) => item.name === key)?.options.find((option) => option.value === value)?.label ||
              value;
            return (
              <button
                type="button"
                key={key}
                aria-label={(fa ? "حذف " : "Remove ") + label}
                onClick={() => push({ [key]: "" })}
              >
                <bdi>{label}</bdi>
                <X size={14} aria-hidden />
              </button>
            );
          })}
          <button
            type="button"
            className="daily-reset"
            onClick={() => push(Object.fromEntries(keys.map((key) => [key, ""])))}
          >
            <RotateCcw size={14} aria-hidden />
            {fa ? "حذف همهٔ فیلترها" : "Reset filters"}
          </button>
        </div>
      )}
    </div>
  );
}
