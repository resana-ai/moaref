"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { idempotency, list, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";

const batch = (form: FormData) => ({ params: { path: { batch_id: text(form, "batch_id") ?? "" } } });

export async function createBatch(form: FormData): Promise<ActionResult<{ id: string }>> {
  const t = await getTranslations("payroll.toast");
  const result = await (
    await api()
  ).POST("/v1/payroll-batches", {
    headers: idempotency(form),
    body: { period: text(form, "period") ?? null, mapping_id: text(form, "mapping_id") ?? null },
  });
  return settle(result, t("created"));
}

export async function exportBatch(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("payroll.toast");
  const result = await (
    await api()
  ).POST("/v1/payroll-batches/{batch_id}/export", {
    ...batch(form),
    headers: idempotency(form),
  });
  return settle(result, t("exported"));
}

export async function markPaid(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("payroll.toast");
  const result = await (
    await api()
  ).POST("/v1/payroll-batches/{batch_id}/mark-paid", {
    ...batch(form),
    headers: idempotency(form),
    body: { except_reward_ids: list(form, "except") },
  });
  return settle(result, t("paid"));
}

export async function reopenBatch(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("payroll.toast");
  const result = await (
    await api()
  ).POST("/v1/payroll-batches/{batch_id}/reopen", {
    ...batch(form),
    headers: idempotency(form),
  });
  return settle(result, t("reopened"));
}
