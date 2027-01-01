"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { idempotency, invalidAmount, list, rials, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";

type Channel = "bale" | "telegram" | "push" | "in_app" | "email";

/** Reject impossible calendar dates before converting a day in Tehran to UTC. */
function at(day: string | undefined, end = false) {
  if (!day || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return null;
  const parsed = new Date(day + "T00:00:00Z");
  if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== day) return null;
  return new Date(`${day}T${end ? "23:59:59" : "00:00:00"}+03:30`);
}

export async function createCampaign(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("campaigns.toast");
  const start = at(text(form, "starts_on"));
  const end = at(text(form, "ends_on"), true);
  const invalid = (field: "starts_on" | "ends_on", reason: string): ActionResult => ({
    ok: false,
    error: { status: 422, title: t("checkDates"), fields: { [field]: reason } },
  });
  if (!start) return invalid("starts_on", t("chooseStart"));
  if (!end) return invalid("ends_on", t("chooseEnd"));
  if (end < start) return invalid("ends_on", t("endsBeforeStart"));
  if (end.getTime() <= Date.now()) return invalid("ends_on", t("alreadyOver"));

  const bonus = rials(form, "bonus_toman");
  if (bonus === null || (text(form, "boost") === "bonus" && bonus === undefined)) return invalidAmount("bonus_toman");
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
      starts_at: start.toISOString(),
      ends_at: end.toISOString(),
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
