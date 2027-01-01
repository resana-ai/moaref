"use client";

import { Input } from "@resana/ui/input";
import { Check, ChevronDown, LoaderCircle, X } from "lucide-react";
import { useLocale } from "next-intl";
import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";

export interface Found {
  id: string;
  label: string;
  note?: string;
}
export interface Hits {
  items: Found[];
  total: number | null;
  next?: string | null;
}

const WORDS = {
  fa: {
    more: "نمایش نتایج بیشتر",
    shown: (n: string) => `${n} نتیجه نمایش داده شد`,
    none: "چیزی پیدا نشد. واژه‌ی دیگری بنویسید.",
    failed: "جستجو انجام نشد. دوباره بنویسید.",
    clear: "پاک کردن انتخاب",
    loading: "در حال جستجو",
    count: (shown: string, total: string) => `${shown} از ${total}؛ برای یافتن بقیه بنویسید.`,
  },
  en: {
    more: "Show more results",
    shown: (n: string) => `${n} results shown`,
    none: "Nothing found. Try another word.",
    failed: "The search did not work. Type again.",
    clear: "Clear the choice",
    loading: "Searching",
    count: (shown: string, total: string) => `${shown} of ${total}. Type to find the others.`,
  },
};

export function RecordPicker({
  label,
  placeholder,
  selected = null,
  search,
  onPick,
  name,
  id,
  required = false,
  disabled = false,
  clearable = true,
  keep = true,
  className = "",
  "aria-describedby": describedBy,
  "aria-invalid": invalid,
}: {
  label: string;
  placeholder: string;
  selected?: Found | null;
  search: (words: string, cursor?: string) => Promise<Hits>;
  onPick?: (found: Found | null) => void;
  name?: string;
  id?: string;
  required?: boolean;
  disabled?: boolean;
  clearable?: boolean;
  keep?: boolean;
  className?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
}) {
  const locale = useLocale() === "fa" ? "fa" : "en";
  const words = WORDS[locale];
  const list = useId();
  const [chosen, setChosen] = useState<Found | null>(selected);
  const [seen, setSeen] = useState(selected?.id);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [hits, setHits] = useState<Hits | null>(null);
  const [state, setState] = useState<"idle" | "busy" | "failed">("idle");
  const [active, setActive] = useState(-1);
  const latest = useRef(0);
  const ask = useRef(search);
  const visited = useRef(new Set<string>());
  const field = useRef<HTMLInputElement>(null);
  if (seen !== selected?.id) {
    setSeen(selected?.id);
    setChosen(selected);
  }
  useEffect(() => {
    ask.current = search;
  }, [search]);

  useEffect(() => {
    if (!open) return;
    const turn = ++latest.current;
    visited.current.clear();
    const wait = setTimeout(
      () => {
        setState("busy");
        ask.current(text.trim()).then(
          (found) => {
            if (turn !== latest.current) return;
            setHits(found);
            setActive(-1);
            setState("idle");
          },
          () => {
            if (turn === latest.current) setState("failed");
          },
        );
      },
      text ? 250 : 0,
    );
    return () => clearTimeout(wait);
  }, [open, text]);

  async function more() {
    const cursor = hits?.next;
    if (!hits || !cursor || state === "busy" || visited.current.has(cursor)) return;
    const turn = ++latest.current;
    visited.current.add(cursor);
    setState("busy");
    field.current?.focus({ preventScroll: true });
    try {
      const page = await ask.current(text.trim(), cursor);
      if (turn !== latest.current) return;
      const records = new Map([...hits.items, ...page.items].map((row) => [row.id, row]));
      const next = page.next && !visited.current.has(page.next) ? page.next : null;
      const items = Array.from(records.values());
      setHits({ items, next, total: next ? page.total : items.length });
      setActive(-1);
      setState("idle");
    } catch {
      if (turn !== latest.current) return;
      visited.current.delete(cursor);
      setState("failed");
    }
  }

  const found = hits?.items ?? [];
  const rows = chosen && !found.some((row) => row.id === chosen.id) ? [chosen, ...found] : found;

  const close = () => {
    latest.current += 1;
    setOpen(false);
    setHits(null);
    setText("");
    setActive(-1);
    setState("idle");
  };
  const pick = (row: Found | null) => {
    if (keep) setChosen(row);
    onPick?.(row);
    close();
  };
  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) return setOpen(true);
      if (!rows.length) return;
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((at) => (at < 0 && step < 0 ? rows.length - 1 : (at + step + rows.length) % rows.length));
    } else if (event.key === "Enter" && open) {
      event.preventDefault();
      const row = rows[active];
      if (row) pick(row);
    }
  };

  const number = (value: number) => value.toLocaleString(locale === "fa" ? "fa-IR" : "en-US");
  return (
    <div
      className={`relative min-w-0 ${className}`}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) close();
      }}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !open) return;
        event.preventDefault();
        event.stopPropagation();
        field.current?.focus({ preventScroll: true });
        close();
      }}
    >
      {name ? <input type="hidden" name={name} value={chosen?.id ?? ""} /> : null}
      <Input
        ref={field}
        id={id}
        role="combobox"
        aria-label={label}
        aria-expanded={open}
        aria-controls={list}
        aria-autocomplete="list"
        aria-describedby={describedBy}
        aria-invalid={invalid}
        aria-activedescendant={open && active >= 0 ? `${list}-${active}` : undefined}
        autoComplete="off"
        value={open ? text : (chosen?.label ?? "")}
        placeholder={chosen?.label ?? placeholder}
        required={required && !chosen}
        disabled={disabled}
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onChange={(event) => {
          setOpen(true);
          latest.current += 1;
          setActive(-1);
          setHits(null);
          setState("idle");
          setText(event.target.value);
        }}
        onKeyDown={onKeyDown}
        className="pe-16"
      />
      <span className="absolute end-2 top-0 flex h-10 items-center gap-1 text-muted">
        {state === "busy" ? <LoaderCircle aria-hidden className="size-4 animate-spin" /> : null}
        {chosen && clearable && !disabled ? (
          <button
            type="button"
            aria-label={`${words.clear}: ${label}`}
            className="rounded-md p-1 hover:text-fg"
            onClick={() => {
              field.current?.focus({ preventScroll: true });
              pick(null);
            }}
          >
            <X aria-hidden className="size-4" />
          </button>
        ) : null}
        <ChevronDown aria-hidden className="size-4" />
      </span>
      {open ? (
        <div className="absolute inset-x-0 top-full z-50 mt-1 overflow-hidden rounded-control border border-line bg-surface text-fg shadow-pop">
          <ul id={list} role="listbox" aria-label={label} className="max-h-64 overflow-y-auto p-1">
            {rows.map((row, at) => (
              <li
                key={row.id}
                id={`${list}-${at}`}
                role="option"
                aria-selected={row.id === chosen?.id}
                onPointerDown={(event) => event.preventDefault()}
                onPointerEnter={() => setActive(at)}
                onClick={() => pick(row)}
                className={`flex cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-sm ${at === active ? "bg-surface-2" : ""}`}
              >
                <span className="min-w-0 flex-1 truncate">{row.label}</span>
                {row.note ? <span className="shrink-0 text-xs text-muted">{row.note}</span> : null}
                {row.id === chosen?.id ? <Check aria-hidden className="size-4 shrink-0" /> : null}
              </li>
            ))}
          </ul>
          {hits?.next ? (
            <button
              type="button"
              aria-controls={list}
              aria-disabled={state === "busy"}
              onMouseDown={(event) => event.preventDefault()}
              onClick={more}
              className="w-full border-t border-line px-3 py-2 text-sm font-medium hover:bg-surface-2"
            >
              {words.more}
            </button>
          ) : null}
          <p role="status" className="border-t border-line px-3 py-2 text-xs text-muted">
            {state === "failed"
              ? words.failed
              : !hits || state === "busy"
                ? words.loading
                : !hits.items.length
                  ? words.none
                  : hits.total === null
                    ? words.shown(number(hits.items.length))
                    : words.count(number(hits.items.length), number(hits.total))}
          </p>
        </div>
      ) : null}
    </div>
  );
}
