"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { flag, idempotency, list, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";

type Status = "in_review" | "interviewing" | "offer" | "hired" | "not_selected";
type Outcome = "duplicate" | "not_duplicate" | "credit_this";
type Decision = "confirmed" | "dismissed";
type Method = "ats_enforced" | "program_attested" | "hr_confirmed";

const id = (form: FormData) => text(form, "referral_id") ?? "";

export async function changeStatus(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("referral.toast");
  const status = text(form, "status") as Status;
  const result = await (
    await api()
  ).POST("/v1/referrals/{referral_id}/status", {
    params: { path: { referral_id: id(form) } },
    headers: idempotency(form),
    body: {
      status,
      reason: text(form, "reason") ?? null,
      hire_date: text(form, "hire_date") ?? null,
      probation_end: text(form, "probation_end") ?? null,
    },
  });
  return settle(result, t("status"));
}

export async function undoStatus(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("referral.toast");
  const result = await (
    await api()
  ).POST("/v1/referrals/{referral_id}/status/undo", {
    params: { path: { referral_id: id(form) } },
    headers: idempotency(form),
  });
  return settle(result, t("undone"));
}

export async function resendInvite(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("referral.toast");
  const result = await (
    await api()
  ).POST("/v1/referrals/{referral_id}/resend", {
    params: { path: { referral_id: id(form) } },
    headers: idempotency(form),
  });
  return settle(result, t("resent"));
}

export async function assignToMe(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("referral.toast");
  const result = await (
    await api()
  ).POST("/v1/referrals/{referral_id}/assign", {
    params: { path: { referral_id: id(form) } },
    headers: idempotency(form),
    body: { user_id: text(form, "user_id") ?? null },
  });
  return settle(result, t("assigned"));
}

export async function addNote(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("referral.toast");
  const result = await (
    await api()
  ).POST("/v1/referrals/{referral_id}/notes", {
    params: { path: { referral_id: id(form) } },
    headers: idempotency(form),
    body: { body: text(form, "body") ?? "" },
  });
  return settle(result, t("noted"));
}

export async function decideDuplicate(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("referral.toast");
  const result = await (
    await api()
  ).POST("/v1/referrals/{referral_id}/duplicate-decision", {
    params: { path: { referral_id: id(form) } },
    headers: idempotency(form),
    body: {
      outcome: text(form, "outcome") as Outcome,
      reason: text(form, "reason") ?? "",
      matched_referral_id: text(form, "matched_referral_id") ?? null,
    },
  });
  return settle(result, t("decided"));
}

export async function reviewConflict(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("referral.toast");
  const result = await (
    await api()
  ).POST("/v1/referrals/{referral_id}/conflict-review", {
    params: { path: { referral_id: id(form) } },
    headers: idempotency(form),
    body: { decision: text(form, "decision") as Decision, reason: text(form, "reason") ?? "" },
  });
  return settle(result, t("decided"));
}

export async function recordPanelExclusion(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("referral.toast");
  const result = await (
    await api()
  ).POST("/v1/referrals/{referral_id}/panel-exclusion", {
    params: { path: { referral_id: id(form) } },
    headers: idempotency(form),
    body: { method: text(form, "method") as Method, note: text(form, "note") ?? null },
  });
  return settle(result, t("excluded"));
}

export async function reviewRelationship(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("referral.toast");
  const result = await (
    await api()
  ).POST("/v1/referrals/{referral_id}/relationship-review", {
    params: { path: { referral_id: id(form) } },
    headers: idempotency(form),
    body: { decision: text(form, "decision") ?? "dismissed", reason: text(form, "reason") ?? "" },
  });
  return settle(result, t("decided"));
}

export async function bulkReferrals(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("referral.toast");
  const action = text(form, "action") as "status" | "resend" | "assign";
  const result = await (
    await api()
  ).POST("/v1/referrals/bulk", {
    headers: idempotency(form),
    body: {
      referral_ids: list(form, "referral_ids"),
      action,
      status: (text(form, "status") as "in_review" | "interviewing" | "not_selected" | undefined) ?? null,
      reason: text(form, "reason") ?? null,
      user_id: flag(form, "to_me") ? (text(form, "user_id") ?? null) : null,
    },
  });
  return settle(result, t("bulk"));
}

/** Kanban drop: the same status change, with no reason (columns that need one are locked). */
export async function moveCard(referralId: string, status: string): Promise<ActionResult> {
  const form = new FormData();
  form.set("referral_id", referralId);
  form.set("status", status);
  return changeStatus(form);
}
