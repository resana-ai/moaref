"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { flag, idempotency, int, list, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";
import { ifMatch } from "@/lib/api/server";

const member = (form: FormData) => ({ params: { path: { member_id: text(form, "member_id") ?? "" } } });

export async function inviteMember(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("members.toast");
  const result = await (
    await api()
  ).POST("/v1/members", {
    headers: idempotency(form),
    body: {
      name: text(form, "name") ?? "",
      mobile: text(form, "mobile") ?? null,
      email: text(form, "email") ?? null,
      employee_code: text(form, "employee_code") ?? null,
      department: text(form, "department") ?? null,
      send_invite: flag(form, "send_invite"),
    },
  });
  return settle(result, t("invited"));
}

export async function updateMember(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("members.toast");
  const result = await (
    await api()
  ).PATCH("/v1/members/{member_id}", {
    ...member(form),
    headers: ifMatch(int(form, "version") ?? 0),
    body: { department: text(form, "department") ?? null, employee_code: text(form, "employee_code") ?? null },
  });
  return settle(result, t("saved"));
}

export async function markLeft(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("members.toast");
  const result = await (
    await api()
  ).PATCH("/v1/members/{member_id}", {
    ...member(form),
    headers: ifMatch(int(form, "version") ?? 0),
    body: { status: "left" },
  });
  return settle(result, t("left"));
}

export async function suspendMember(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("members.toast");
  const result = await (
    await api()
  ).POST("/v1/members/{member_id}/suspend", {
    ...member(form),
    headers: idempotency(form),
    body: { reason: text(form, "reason") ?? "" },
  });
  return settle(result, t("suspended"));
}

export async function reinstateMember(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("members.toast");
  const result = await (
    await api()
  ).POST("/v1/members/{member_id}/reinstate", { ...member(form), headers: idempotency(form) });
  return settle(result, t("reinstated"));
}

export async function resendMemberInvite(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("members.toast");
  const result = await (
    await api()
  ).POST("/v1/members/{member_id}/resend-invite", { ...member(form), headers: idempotency(form) });
  return settle(result, t("resent"));
}

export async function adjustPoints(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("members.toast");
  const result = await (
    await api()
  ).POST("/v1/members/{member_id}/points-adjustments", {
    ...member(form),
    headers: idempotency(form),
    body: { points: int(form, "points") ?? 0, note: text(form, "note") ?? "" },
  });
  return settle(result, t("adjusted"));
}

export async function bulkMembers(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("members.toast");
  const result = await (
    await api()
  ).POST("/v1/members/bulk", {
    headers: idempotency(form),
    body: {
      member_ids: list(form, "member_ids"),
      action: (text(form, "action") ?? "resend_invite") as "resend_invite" | "set_department" | "deactivate",
      department: text(form, "department") ?? null,
    },
  });
  return settle(result, t("bulk"));
}

export async function createInviteLink(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("members.toast");
  const domains = (text(form, "domains") ?? "")
    .split(/[\s,،]+/)
    .map((d) => d.trim().replace(/^@/, ""))
    .filter(Boolean);
  const result = await (
    await api()
  ).POST("/v1/invite-links", {
    headers: idempotency(form),
    body: {
      allowed_domains: domains,
      expires_in_days: int(form, "days") ?? 14,
      max_uses: int(form, "max_uses") ?? null,
    },
  });
  return settle(result, t("linkCreated"));
}

export async function revokeInviteLink(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("members.toast");
  const result = await (
    await api()
  ).DELETE("/v1/invite-links/{link_id}", {
    params: { path: { link_id: text(form, "link_id") ?? "" } },
  });
  return settle(result, t("linkRevoked"));
}
