"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { idempotency, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";

export async function decideAppeal(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("appeals");
  const result = await (
    await api()
  ).POST("/v1/appeals/{appeal_id}/decide", {
    params: { path: { appeal_id: text(form, "appeal_id") ?? "" } },
    headers: idempotency(form),
    body: { decision: text(form, "decision") as "upheld" | "dismissed", reason: text(form, "reason") ?? "" },
  });
  return settle(result, t("decided"));
}
