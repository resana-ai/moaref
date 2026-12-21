"use client";

import { Button } from "@resana/ui/button";
import { Input } from "@resana/ui/input";
import { Kanban, type KanbanColumn } from "@resana/ui/kanban";
import { toast } from "@resana/ui/toast";
import { ChevronLeft, ChevronRight, Search, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useLayoutEffect, useRef, useState, useTransition } from "react";
import { AppLink } from "@/components/app-link";
import { FlagBadges } from "@/components/status";
import { formatter } from "@/lib/format";
import { moveCard } from "../actions";
import { type Cursors, type Lane, lanes, pageSize } from "./columns";
import { loadBoard } from "./load";

type Data = Awaited<ReturnType<typeof loadBoard>>;
type View = { q: string; cursors: Cursors };
type Position = View & {
  scope: string;
  until: number;
  card: string;
  left: number;
  top: Record<string, number>;
  windowY: number;
};

// One short-lived return position per tab. No candidate rows, URLs or persistent storage.
let previous: Position | null = null;

function readPosition(scope: string, view: View, card: string, root: HTMLElement): Position {
  const left = root.querySelector("[data-kanban]")?.scrollLeft ?? 0;
  const top = Object.fromEntries(
    lanes.map(({ id }) => [id, root.querySelector(`[data-lane="${id}"] [data-cards]`)?.scrollTop ?? 0]),
  );
  return { ...view, scope, card, left, top, windowY: window.scrollY, until: Date.now() + 15 * 60_000 };
}

function restorePosition(saved: Position, root: HTMLElement) {
  const container = root.querySelector("[data-kanban]");
  if (container) container.scrollLeft = saved.left;
  for (const { id } of lanes) {
    const list = root.querySelector(`[data-lane="${id}"] [data-cards]`);
    if (list) list.scrollTop = saved.top[id] ?? 0;
  }
  window.scrollTo(0, saved.windowY);
  const card = root.querySelector<HTMLElement>(`[data-card="${CSS.escape(saved.card)}"] a`);
  if (card) card.focus({ preventScroll: true });
  else root.querySelector("input")?.focus();
}

export function Board({ initial }: { initial: Data }) {
  const t = useTranslations("referrals");
  const status = useTranslations("status.referral");
  const common = useTranslations("common");
  const f = formatter(useLocale());
  const [pages, setPages] = useState(initial.pages);
  const [view, setView] = useState<View>({ q: "", cursors: {} });
  const [query, setQuery] = useState("");
  const [pending, start] = useTransition();
  const [failed, setFailed] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const restore = useRef<Position | null>(null);
  const resetLane = useRef<Lane | "all" | null>(null);

  function update(next: View, only?: Lane, position?: Position, move?: { card: string; to: string }) {
    start(async () => {
      setFailed(false);
      try {
        if (move) {
          const result = await moveCard(move.card, move.to);
          if (!result.ok) {
            toast({ title: result.error.title, description: result.error.detail ?? undefined, tone: "danger" });
            return;
          }
          toast({ title: t("moved"), tone: "success" });
        }
        const cursors = Object.fromEntries(lanes.map(({ id }) => [id, next.cursors[id]?.at(-1)]));
        const data = await loadBoard(next.q, cursors, only);
        if (data.scope !== initial.scope) {
          window.location.reload();
          return;
        }
        restore.current = position ?? null;
        resetLane.current = move || position ? null : (only ?? "all");
        setPages((current) =>
          only ? current.map((p) => data.pages.find((page) => page.id === p.id) ?? p) : data.pages,
        );
        setView(next);
        setQuery(next.q);
      } catch {
        setFailed(true);
      }
    });
  }

  useEffect(() => {
    const saved = previous;
    previous = null;
    if (saved && saved.scope === initial.scope && saved.until > Date.now())
      update({ q: saved.q, cursors: saved.cursors }, undefined, saved);
    // Only on entry or when navigating back to a cached board.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initial.scope]);

  useLayoutEffect(() => {
    if (!root.current) return;
    if (restore.current) restorePosition(restore.current, root.current);
    restore.current = null;
    if (resetLane.current) {
      const selector = resetLane.current === "all" ? "[data-cards]" : `[data-lane="${resetLane.current}"] [data-cards]`;
      root.current.querySelectorAll(selector).forEach((list) => {
        list.scrollTop = 0;
      });
      resetLane.current = null;
    }
  }, [pages]);

  const columns: KanbanColumn[] = lanes.map((lane) => {
    const page = pages.find((p) => p.id === lane.id);
    const canMove = initial.recruiter && lane.moves.length > 0;
    return {
      id: lane.id,
      title: status(lane.id),
      tone: lane.tone,
      moves: lane.moves,
      total: page?.total,
      cards: (page?.items ?? []).map((row) => {
        const name = row.name ?? t("anonymous");
        return {
          id: row.id,
          label: name,
          content: (
            <div className="flex min-w-0 flex-col gap-1.5 [overflow-wrap:anywhere]">
              <AppLink
                href={`/referrals/${row.id}?from=board`}
                prefetch={false}
                onNavigate={() => {
                  if (root.current) previous = readPosition(initial.scope, view, row.id, root.current);
                }}
                className={`flex min-h-11 items-center font-medium hover:underline ${canMove ? "pe-9" : ""}`}
              >
                <bdi>{name}</bdi>
              </AppLink>
              <span className="text-xs text-muted">
                <bdi>{row.job}</bdi>
              </span>
              <span className="flex flex-wrap items-center gap-2 text-xs text-muted">
                <FlagBadges flags={row.flags} />
                <span className="tabular">
                  {t("daysInStatus")}: {f.number(row.days)}
                </span>
              </span>
            </div>
          ),
        };
      }),
    };
  });
  return (
    <div ref={root} aria-busy={pending}>
      {initial.recruiter && (
        <form
          role="search"
          className="mb-5 flex flex-col gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            update({ q: query.trim(), cursors: {} });
          }}
        >
          <div className="flex max-w-2xl items-center gap-2">
            <Input
              aria-label={t("candidate")}
              aria-describedby="board-hint"
              maxLength={80}
              value={query}
              autoComplete="off"
              placeholder={t("candidate")}
              disabled={pending}
              onChange={(e) => setQuery(e.target.value)}
              className="h-11"
            />
            {(query || view.q) && (
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="size-11 shrink-0"
                aria-label={t("boardClear")}
                disabled={pending}
                onClick={() => update({ q: "", cursors: {} })}
              >
                <X />
              </Button>
            )}
            <Button type="submit" disabled={pending} className="min-h-11">
              <Search />
              {common("search")}
            </Button>
          </div>
          <p className="max-w-2xl text-xs leading-5 text-muted" id="board-hint">
            {t("searchHint")}
          </p>
        </form>
      )}
      {failed && (
        <p role="alert" className="mb-3 text-sm text-danger">
          {t("boardFailed")}
        </p>
      )}
      <Kanban
        columns={columns}
        emptyText={t("boardEmpty")}
        onMove={
          pending || !initial.recruiter ? undefined : (card, to) => update(view, undefined, undefined, { card, to })
        }
        footer={(column) => {
          const id = column.id as Lane;
          const page = pages.find((p) => p.id === id);
          const history = view.cursors[id] ?? [];
          const index = history.length * pageSize;
          if (!page || (!history.length && !page.next)) return null;
          const turn = (stack: string[]) => update({ ...view, cursors: { ...view.cursors, [id]: stack } }, id);
          return (
            <nav aria-label={status(id)} className="mt-auto flex items-center justify-between gap-2">
              <Button
                variant="outline"
                size="icon"
                className="size-11"
                aria-label={t("boardPrevious")}
                disabled={pending || !history.length}
                onClick={() => turn(history.slice(0, -1))}
              >
                <ChevronLeft className="rtl:rotate-180" />
              </Button>
              <span className="tabular text-xs text-muted" aria-live="polite">
                {page.items.length
                  ? t("boardRange", {
                      start: f.number(index + 1),
                      end: f.number(index + page.items.length),
                      total: f.number(page.total),
                    })
                  : t("boardEmpty")}
              </span>
              <Button
                variant="outline"
                size="icon"
                className="size-11"
                aria-label={common("nextPage")}
                disabled={pending || !page.next}
                onClick={() => {
                  if (page.next) turn([...history, page.next]);
                }}
              >
                <ChevronRight className="rtl:rotate-180" />
              </Button>
            </nav>
          );
        }}
      />
    </div>
  );
}
