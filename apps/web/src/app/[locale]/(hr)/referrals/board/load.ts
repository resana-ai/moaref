"use server";

import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { isRecruiter, isStaff } from "@/lib/roles";
import { getMe } from "@/lib/session";
import { type Lane, lanes, pageSize } from "./columns";

/** Never follow the next cursor automatically, even for the largest queues. */
export async function loadBoard(q = "", cursors: Partial<Record<Lane, string>> = {}, only?: Lane) {
  const me = await getMe();
  if (!me || !isStaff(me) || typeof q !== "string" || q.length > 80) throw new Error("Invalid board request");
  const recruiter = isRecruiter(me);
  const client = await api();
  const pages = await Promise.all(
    lanes
      .filter(({ id }) => !only || only === id)
      .map(async ({ id }) => {
        const cursor = cursors[id];
        if (cursor !== undefined && (typeof cursor !== "string" || cursor.length > 512))
          throw new Error("Invalid cursor");
        const page = unwrap(
          await client.GET("/v1/referrals", {
            params: {
              query: {
                status: [id],
                q: (recruiter && q.trim()) || undefined,
                limit: pageSize,
                sort: "days_in_status",
                cursor,
              },
            },
          }),
        );
        return {
          id,
          next: page.next_cursor,
          total: page.total ?? page.items.length,
          items: page.items.map((row) => ({
            id: row.id,
            name: typeof row.candidate.name === "string" ? row.candidate.name : null,
            job: row.job.title,
            flags: row.flags,
            days: row.days_in_status,
          })),
        };
      }),
  );
  return { scope: JSON.stringify([me.org_id, me.id, recruiter]), recruiter, pages };
}
