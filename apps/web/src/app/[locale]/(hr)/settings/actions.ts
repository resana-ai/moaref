"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { flag, idempotency, int, list, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";
import { ifMatch } from "@/lib/api/server";

type Digest = "off" | "daily" | "instant";
type Kind = "kadr" | "core" | "webhook" | "email" | "csv" | "none";
type Event =
  | "moaref.referral.submitted"
  | "moaref.referral.status_changed"
  | "moaref.reward.approved"
  | "moaref.reward.paid"
  | "moaref.payroll_batch.exported";
type Source =
  | "employee_code"
  | "referrer_name"
  | "amount"
  | "payroll_item_code"
  | "description"
  | "period"
  | "reward_id"
  | "hire_date";

export async function saveSettings(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).PATCH("/v1/settings", {
    headers: ifMatch(int(form, "version") ?? 0),
    body: {
      daily_direct_limit: int(form, "daily_direct_limit") ?? null,
      stale_referral_days: int(form, "stale_referral_days") ?? null,
      payroll_cutoff_day: int(form, "payroll_cutoff_day") ?? null,
      retention_months: int(form, "retention_months") ?? null,
      hr_digest: (text(form, "hr_digest") as Digest | undefined) ?? null,
      default_ats_connection_id: text(form, "default_ats_connection_id") ?? null,
      payroll_mapping_id: text(form, "payroll_mapping_id") ?? null,
    },
  });
  return settle(result, t("saved"));
}

export async function saveBranding(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).PATCH("/v1/settings", {
    headers: ifMatch(int(form, "version") ?? 0),
    body: {
      branding: {
        name: text(form, "name") ?? null,
        logo_url: text(form, "logo_url") ?? null,
        accent: text(form, "accent") ?? null,
        welcome: text(form, "welcome") ?? null,
      },
    },
  });
  return settle(result, t("saved"));
}

export async function createConnection(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const kind = (text(form, "kind") ?? "email") as Kind;
  const result = await (
    await api()
  ).POST("/v1/ats-connections", {
    headers: idempotency(form),
    body: {
      name: text(form, "name") ?? "",
      kind,
      endpoint: kind === "webhook" ? (text(form, "endpoint") ?? null) : null,
      email_to: kind === "email" ? (text(form, "email_to") ?? null) : null,
      schedule: kind === "csv" ? ((text(form, "schedule") as "daily" | "weekly" | undefined) ?? "daily") : null,
      make_default: flag(form, "make_default"),
    },
  });
  return settle(result, t("connected"));
}

export async function testConnection(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).POST("/v1/ats-connections/{connection_id}/test", {
    params: { path: { connection_id: text(form, "connection_id") ?? "" } },
    headers: idempotency(form),
  });
  return settle(result, t("tested"));
}

export async function retryDelivery(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).POST("/v1/ats-connections/{connection_id}/deliveries/{delivery_id}/retry", {
    params: {
      path: { connection_id: text(form, "connection_id") ?? "", delivery_id: text(form, "delivery_id") ?? "" },
    },
    headers: idempotency(form),
  });
  return settle(result, t("retried"));
}

export async function removeConnection(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).DELETE("/v1/ats-connections/{connection_id}", {
    params: { path: { connection_id: text(form, "connection_id") ?? "" }, query: { pending: "cancel" } },
  });
  return settle(result, t("removed"));
}

export async function createMapping(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const sources = list(form, "source") as Source[];
  const result = await (
    await api()
  ).POST("/v1/payroll-mappings", {
    headers: idempotency(form),
    body: {
      name: text(form, "name") ?? "",
      format: (text(form, "format") ?? "xlsx") as "csv" | "xlsx",
      encoding: (text(form, "encoding") ?? "utf8_bom") as "utf8_bom" | "windows_1256",
      amount_unit: (text(form, "amount_unit") ?? "IRR") as "IRR" | "IRT",
      date_format: (text(form, "date_format") ?? "jalali") as "jalali" | "gregorian",
      columns: sources.map((source) => ({ source, header: text(form, `header_${source}`) ?? source })),
      payroll_item_code: text(form, "payroll_item_code") ?? "",
    },
  });
  return settle(result, t("mappingSaved"));
}

export async function deleteMapping(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).DELETE("/v1/payroll-mappings/{mapping_id}", {
    params: { path: { mapping_id: text(form, "mapping_id") ?? "" } },
  });
  return settle(result, t("removed"));
}

export async function createWebhook(form: FormData): Promise<ActionResult<{ secret?: string | null }>> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).POST("/v1/webhooks", {
    headers: idempotency(form),
    body: {
      url: text(form, "url") ?? "",
      events: list(form, "events") as Event[],
      description: text(form, "description") ?? null,
    },
  });
  return settle(result, t("webhookSaved"));
}

export async function testWebhook(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).POST("/v1/webhooks/{webhook_id}/test", {
    params: { path: { webhook_id: text(form, "webhook_id") ?? "" } },
    headers: idempotency(form),
  });
  return settle(result, t("tested"));
}

export async function toggleWebhook(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).PATCH("/v1/webhooks/{webhook_id}", {
    params: { path: { webhook_id: text(form, "webhook_id") ?? "" } },
    body: { active: text(form, "active") === "true" },
  });
  return settle(result, t("saved"));
}

export async function deleteWebhook(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).DELETE("/v1/webhooks/{webhook_id}", {
    params: { path: { webhook_id: text(form, "webhook_id") ?? "" } },
  });
  return settle(result, t("removed"));
}

export async function connectBot(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).POST("/v1/settings/bots", {
    headers: idempotency(form),
    body: {
      provider: text(form, "provider") === "bale" ? "bale" : "telegram",
      bot_token: text(form, "bot_token") ?? "",
    },
  });
  return settle(result, t("botConnected"));
}

export async function disconnectBot(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).DELETE("/v1/settings/bots/{connection_id}", {
    params: { path: { connection_id: text(form, "connection_id") ?? "" } },
  });
  return settle(result, t("removed"));
}

/** Core's test delivery to Moaref's bot hook; succeeds only when the hook took it. */
export async function pingBotHook(): Promise<ActionResult> {
  const t = await getTranslations("settings.bots");
  const result = await (await api()).POST("/v1/settings/bots/ping");
  const settled = await settle(result);
  if (!settled.ok || !result.data) return settled;
  const ping = result.data;
  if (ping.status === "delivered")
    return { ok: true, message: t("pingDelivered", { status: ping.response_status ?? 200 }) };
  return {
    ok: false,
    error: { status: 502, title: ping.status === "pending" ? t("pingPending") : t("pingFailed"), detail: ping.error },
  };
}

export async function saveHiringStat(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("settings.toast");
  const result = await (
    await api()
  ).PUT("/v1/hiring-stats/{period}", {
    params: { path: { period: text(form, "period") ?? "" } },
    body: { total_hires: int(form, "total_hires") ?? 0 },
  });
  return settle(result, t("saved"));
}
