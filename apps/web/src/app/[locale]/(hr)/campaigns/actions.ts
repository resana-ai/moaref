"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { idempotency, list, rials, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";

type Channel = "bale" | "telegram" | "push" | "in_app" | "email";

/** Tehran midnight of a typed date (YYYY-MM-DD) as an ISO timestamp. */
const at = (day: string | undefined, end = false) =>
  day ? new Date(`${day}T${end ? "23:59:59" : "00:00:00"}+03:30`).toISOString() : "";

export async function createCampaign(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("campaigns.toast");
  const bonus = rials(form, "bonus_toman");
  const multiplier = text(form, "multiplier");
  const result = await (
    await api()
  ).POST("/v1/campaigns", {
    headers: idempotency(form),
    body: {
      program_id: text(form, "program_id") ?? "",
      name: text(form, "name") ?? "",
      job_ids: list(form, "job_ids"),
      multiplier: multiplier ?? null,
      bonus: bonus === undefined ? null : { amount: bonus, currency: "IRR" },
      starts_at: at(text(form, "starts_on")),
      ends_at: at(text(form, "ends_on"), true),
      announcement: text(form, "announcement") ?? null,
      channels: list(form, "channels") as Channel[],
    },
  });
  return settle(result, t("created"));
}

export async function announceCampaign(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("campaigns.toast");
  const result = await (
    await api()
  ).POST("/v1/campaigns/{campaign_id}/announce", {
    params: { path: { campaign_id: text(form, "campaign_id") ?? "" } },
    headers: idempotency(form),
    body: { confirm: true },
  });
  return settle(result, t("announced"));
}

export async function endCampaign(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("campaigns.toast");
  const result = await (
    await api()
  ).POST("/v1/campaigns/{campaign_id}/end", {
    params: { path: { campaign_id: text(form, "campaign_id") ?? "" } },
    headers: idempotency(form),
    body: { reason: text(form, "reason") ?? "" },
  });
  return settle(result, t("ended"));
}

export async function deleteCampaign(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("campaigns.toast");
  const result = await (
    await api()
  ).DELETE("/v1/campaigns/{campaign_id}", {
    params: { path: { campaign_id: text(form, "campaign_id") ?? "" } },
  });
  return settle(result, t("deleted"));
}
