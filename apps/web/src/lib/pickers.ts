"use server";

import type { Hits } from "@/components/record-picker";
import { api } from "./api/client";
import { unwrap } from "./api/server";
import { getMe } from "./session";

/** Open jobs this member may refer somebody to directly, searched by title, department or city. */
export async function findReferableJobs(q: string, cursor?: string): Promise<Hits> {
  const me = await getMe();
  const enabled = new Set((me?.programs ?? []).filter((p) => p.direct_referral_enabled && p.accepted).map((p) => p.id));
  const client = await api();
  const words = typeof q === "string" ? q.slice(0, 100) || undefined : undefined;
  if (!enabled.size) return { items: [], total: 0 };
  // A page can consist entirely of jobs in programs that allow only link referrals.
  const visited = new Set<string>();
  do {
    if (cursor) visited.add(cursor);
    const page = unwrap(await client.GET("/v1/me/jobs", { params: { query: { q: words, limit: 20, cursor } } }));
    cursor = page.next_cursor ?? undefined;
    if (cursor && visited.has(cursor)) throw new Error("Repeated jobs cursor");
    const items = page.items
      .filter((j) => enabled.has(j.program_id))
      .map((j) => ({
        id: j.job_id,
        label: j.title,
        note: [j.city, j.job_id.slice(-6)].filter(Boolean).join(" · "),
      }));
    if (items.length) return { items, total: null, next: cursor ?? null };
  } while (cursor);
  return { items: [], total: 0 };
}
