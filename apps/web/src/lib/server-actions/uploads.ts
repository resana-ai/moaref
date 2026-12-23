"use server";

import type { ActionResult } from "@/lib/action-result";
import { settle } from "@/lib/actions";
import { api } from "@/lib/api/client";

export interface ImportState {
  id: string;
  status: string;
  dry_run: boolean;
  rows_total: number;
  rows_ok: number;
  rows_failed: number;
  errors: { [key: string]: unknown }[];
}

/** A presigned upload slot in Resana Core files; the browser PUTs the bytes to `upload_url`. */
export async function prepareUpload(
  filename: string,
  contentType: string,
  size: number,
): Promise<ActionResult<{ file_id: string; upload_url: string }>> {
  const result = await (
    await api()
  ).POST("/v1/uploads", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    body: { filename, content_type: contentType || "text/csv", size },
  });
  return settle(result);
}

export async function startImport(
  kind: "jobs" | "members",
  fileId: string,
  options: { dryRun: boolean; programId?: string; sendInvites?: boolean },
): Promise<ActionResult<ImportState>> {
  const client = await api();
  const headers = { "Idempotency-Key": crypto.randomUUID() };
  const result =
    kind === "jobs"
      ? await client.POST("/v1/jobs/import", {
          headers,
          body: { source: "csv", program_id: options.programId ?? "", file_id: fileId, dry_run: options.dryRun },
        })
      : await client.POST("/v1/members/import", {
          headers,
          body: { file_id: fileId, dry_run: options.dryRun, send_invites: options.sendInvites ?? true },
        });
  return settle(result);
}

export async function importStatus(kind: "jobs" | "members", id: string): Promise<ImportState | null> {
  const client = await api();
  const { data } =
    kind === "jobs"
      ? await client.GET("/v1/jobs/import/{import_id}", { params: { path: { import_id: id } } })
      : await client.GET("/v1/members/import/{import_id}", { params: { path: { import_id: id } } });
  return data ?? null;
}
