"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { flag, idempotency, int, invalidAmount, list, rials, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";
import { ifMatch } from "@/lib/api/server";

const target = (form: FormData) => ({
  params: { path: { reward_id: text(form, "reward_id") ?? "" } },
});
const version = (form: FormData) => ifMatch(int(form, "version") ?? 0);

export async function confirmEmployment(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("rewards.toast");
  const result = await (
    await api()
  ).POST("/v1/rewards/{reward_id}/confirm-employment", {
    ...target(form),
    headers: { ...idempotency(form), ...version(form) },
    body: { both_employed: flag(form, "both_employed"), note: text(form, "note") ?? null },
  });
  return settle(result, t("confirmed"));
}

export async function approveReward(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("rewards.toast");
  const result = await (
    await api()
  ).POST("/v1/rewards/{reward_id}/approve", {
    ...target(form),
    headers: { ...idempotency(form), ...version(form) },
    body: { note: text(form, "note") ?? null },
  });
  return settle(result, t("approved"));
}

export async function rejectReward(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("rewards.toast");
  const result = await (
    await api()
  ).POST("/v1/rewards/{reward_id}/reject", {
    ...target(form),
    headers: { ...idempotency(form), ...version(form) },
    body: { reason: text(form, "reason") ?? "" },
  });
  return settle(result, t("rejected"));
}

export async function voidReward(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("rewards.toast");
  const result = await (
    await api()
  ).POST("/v1/rewards/{reward_id}/void", {
    ...target(form),
    headers: { ...idempotency(form), ...version(form) },
    body: { reason: text(form, "reason") ?? "" },
  });
  return settle(result, t("voided"));
}

export async function holdReward(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("rewards.toast");
  const result = await (
    await api()
  ).POST("/v1/rewards/{reward_id}/hold", {
    ...target(form),
    headers: idempotency(form),
    body: { reason: text(form, "reason") ?? "" },
  });
  return settle(result, t("held"));
}

export async function releaseReward(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("rewards.toast");
  const result = await (
    await api()
  ).POST("/v1/rewards/{reward_id}/release", {
    ...target(form),
    headers: idempotency(form),
  });
  return settle(result, t("released"));
}

export async function editReward(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("rewards.toast");
  const amount = rials(form, "amount_toman");
  if (amount === null) return invalidAmount("amount_toman");
  const result = await (
    await api()
  ).PATCH("/v1/rewards/{reward_id}", {
    ...target(form),
    headers: version(form),
    body: {
      amount: amount === undefined ? null : { amount, currency: "IRR" },
      eligible_at: text(form, "eligible_at") ?? null,
      reason: text(form, "reason") ?? "",
    },
  });
  return settle(result, t("edited"));
}

export async function bulkApprove(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("rewards.toast");
  const result = await (
    await api()
  ).POST("/v1/rewards/bulk-approve", {
    headers: idempotency(form),
    body: { reward_ids: list(form, "reward_ids"), note: text(form, "note") ?? null },
  });
  return settle(result, t("bulk"));
}

export async function bulkConfirm(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("rewards.toast");
  const result = await (
    await api()
  ).POST("/v1/rewards/bulk-confirm-employment", {
    headers: idempotency(form),
    body: { reward_ids: list(form, "reward_ids"), note: text(form, "note") ?? null },
  });
  return settle(result, t("bulk"));
}
