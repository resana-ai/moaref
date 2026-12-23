"use server";

import type { ActionResult } from "@/lib/action-result";
import { settle } from "@/lib/actions";
import { api } from "@/lib/api/client";

type Kind = "referrals" | "rewards" | "members" | "report";
type Report = "overview" | "funnel" | "members" | "rewards" | "channels";

export interface ExportState {
  id: string;
  status: "queued" | "running" | "completed" | "failed" | "expired";
  rows: number;
  download_url?: string | null;
}

/** Start an asynchronous export (CSV or XLSX); the file link appears when it completes. */
export async function startExport(
  kind: Kind,
  format: "csv" | "xlsx",
  report?: Report,
  filters?: Record<string, string>,
): Promise<ActionResult<ExportState>> {
  const result = await (
    await api()
  ).POST("/v1/exports", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    body: { kind, format, report: report ?? null, filters: filters ?? {}, include_contact: false },
  });
  return settle(result);
}

export async function exportStatus(id: string): Promise<ExportState | null> {
  const { data } = await (await api()).GET("/v1/exports/{export_id}", { params: { path: { export_id: id } } });
  return data ?? null;
}
