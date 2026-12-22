"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { flag, idempotency, int, list, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";

type Relationship = "former_colleague" | "friend" | "classmate" | "family" | "acquaintance" | "other";
type Channel = "bale" | "telegram" | "in_app" | "email" | "push";

export async function acceptTerms(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("portal.toast");
  const result = await (
    await api()
  ).POST("/v1/me/terms/accept", {
    headers: idempotency(form),
    body: { program_id: text(form, "program_id") ?? "", version: int(form, "version") ?? 1 },
  });
  return settle(result, t("accepted"));
}

export async function createShareLink(form: FormData): Promise<ActionResult<{ id: string; url: string }>> {
  const t = await getTranslations("portal.toast");
  const result = await (
    await api()
  ).POST("/v1/me/share-links", {
    headers: idempotency(form),
    body: {
      job_id: text(form, "job_id") ?? "",
      campaign_id: text(form, "campaign_id") ?? null,
      show_name: form.has("show_name") ? flag(form, "show_name") : null,
    },
  });
  return settle(result, t("linkReady"));
}

export async function revokeShareLink(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("portal.toast");
  const result = await (
    await api()
  ).DELETE("/v1/me/share-links/{link_id}", {
    params: { path: { link_id: text(form, "link_id") ?? "" } },
  });
  return settle(result, t("linkRevoked"));
}

export async function referDirectly(
  form: FormData,
): Promise<ActionResult<{ id: string; daily_direct_remaining: number; candidate: { [key: string]: unknown } }>> {
  const t = await getTranslations("portal.toast");
  const result = await (
    await api()
  ).POST("/v1/me/referrals", {
    headers: idempotency(form),
    body: {
      job_id: text(form, "job_id") ?? "",
      candidate: { name: text(form, "name") ?? "", mobile: text(form, "mobile") ?? "" },
      relationship: (text(form, "relationship") as Relationship | undefined) ?? null,
      relationship_note: text(form, "relationship_note") ?? null,
      endorsement: text(form, "endorsement") ?? null,
      channel: "sms",
    },
  });
  return settle(result, t("invited"));
}

export async function declareRelationship(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("portal.toast");
  const result = await (
    await api()
  ).POST("/v1/me/referrals/{referral_id}/relationship", {
    params: { path: { referral_id: text(form, "referral_id") ?? "" } },
    headers: idempotency(form),
    body: { relationship: (text(form, "relationship") ?? "other") as Relationship, note: text(form, "note") ?? null },
  });
  return settle(result, t("saved"));
}

export async function cancelReferral(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("portal.toast");
  const result = await (
    await api()
  ).POST("/v1/me/referrals/{referral_id}/cancel", {
    params: { path: { referral_id: text(form, "referral_id") ?? "" } },
    headers: idempotency(form),
  });
  return settle(result, t("cancelled"));
}

export async function fileAppeal(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("portal.toast");
  const result = await (
    await api()
  )
    .POST("/v1/me/appeals", {
      headers: idempotency(form),
      signal: AbortSignal.timeout(18000),
      body: {
        subject: (text(form, "subject") ?? "credit") as "credit" | "reward_rejection" | "reward_amount",
        referral_id: text(form, "referral_id") ?? null,
        reward_id: text(form, "reward_id") ?? null,
        body: text(form, "body") ?? "",
        supporting_info: text(form, "supporting_info") ?? null,
      },
    })
    .catch(() => null);
  if (!result) {
    const receipt = await getTranslations("employeeReceipt");
    return { ok: false, error: { status: 504, title: receipt("uncertain") } };
  }
  return settle(result, t("appealed"));
}

export async function savePreferences(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("portal.toast");
  const result = await (
    await api()
  ).PUT("/v1/me/preferences", {
    body: {
      show_name_on_links: flag(form, "show_name_on_links"),
      leaderboard_opt_in: flag(form, "leaderboard_opt_in"),
      channels: list(form, "channels") as Channel[],
      language: (text(form, "language") ?? "fa") as "fa" | "en",
    },
  });
  return settle(result, t("saved"));
}

export async function linkChannel(channel: "bale" | "telegram"): Promise<ActionResult<{ deep_link: string }>> {
  const result = await (
    await api()
  ).POST("/v1/me/channel-links", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    body: { channel },
  });
  return settle(result);
}

export async function unlinkChannel(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("portal.toast");
  const result = await (
    await api()
  ).DELETE("/v1/me/channel-links/{channel}", {
    params: { path: { channel: text(form, "channel") ?? "" } },
  });
  return settle(result, t("unlinked"));
}
