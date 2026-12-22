"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { flag, idempotency, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";

type ResumeType =
  | "application/pdf"
  | "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
  | "image/jpeg"
  | "image/png";

/**
 * Résumé upload slot for a candidate who signed in (kept 24 h unless they confirm). `via` is the
 * share-link code or the invitation token the page was opened with.
 */
export async function resumeSlot(
  via: { code: string } | { token: string },
  file: { name: string; type: string; size: number },
): Promise<ActionResult<{ file_id: string; upload_url?: string | null }>> {
  const client = await api();
  const headers = { "Idempotency-Key": crypto.randomUUID() };
  const body = { filename: file.name, content_type: file.type as ResumeType, size: file.size };
  const result =
    "code" in via
      ? await client.POST("/v1/public/apply/{code}/resume", { params: { path: { code: via.code } }, headers, body })
      : await client.POST("/v1/public/invitations/{token}/resume", {
          params: { path: { token: via.token } },
          headers,
          body,
        });
  return settle(result);
}

export async function apply(form: FormData): Promise<ActionResult<{ referral_id: string; status: string }>> {
  const t = await getTranslations("public.toast");
  const result = await (
    await api()
  ).POST("/v1/public/apply/{code}", {
    params: { path: { code: text(form, "code") ?? "" } },
    headers: idempotency(form),
    body: {
      name: text(form, "name") ?? "",
      email: text(form, "email") ?? null,
      resume_file_id: text(form, "resume_file_id") ?? null,
      job_id: text(form, "job_id") ?? null,
      consent: true,
      referrer_can_see_status: flag(form, "referrer_can_see_status"),
      channel: text(form, "channel") ?? null,
    },
  });
  return settle(result, t("applied"));
}

export async function confirmInvitation(
  form: FormData,
): Promise<ActionResult<{ referral_id: string; status: string }>> {
  const t = await getTranslations("public.toast");
  const result = await (
    await api()
  ).POST("/v1/public/invitations/{token}/confirm", {
    params: { path: { token: text(form, "token") ?? "" } },
    headers: idempotency(form),
    body: {
      name: text(form, "name") ?? "",
      email: text(form, "email") ?? null,
      resume_file_id: text(form, "resume_file_id") ?? null,
      consent: true,
      referrer_can_see_status: flag(form, "referrer_can_see_status"),
      relationship_incorrect: flag(form, "relationship_incorrect"),
    },
  });
  return settle(result, t("confirmed"));
}

export async function declineInvitation(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("public.toast");
  const result = await (
    await api()
  ).POST("/v1/public/invitations/{token}/decline", {
    params: { path: { token: text(form, "token") ?? "" } },
    headers: idempotency(form),
  });
  return settle(result, t("declined"));
}

export async function reportInvitation(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("public.toast");
  const result = await (
    await api()
  ).POST("/v1/public/invitations/{token}/report", {
    params: { path: { token: text(form, "token") ?? "" } },
    headers: idempotency(form),
  });
  return settle(result, t("reported"));
}

export async function requestCode(
  token: string,
): Promise<ActionResult<{ otp_id: string; destination_masked: string }>> {
  const result = await (
    await api()
  ).POST("/v1/public/referrals/{token}/otp", {
    params: { path: { token } },
    headers: { "Idempotency-Key": crypto.randomUUID() },
  });
  return settle(result);
}

export async function statusAction(
  token: string,
  kind: "show" | "hide" | "withdraw" | "export" | "erase",
  proof: { otp_id: string; code: string },
): Promise<ActionResult> {
  const t = await getTranslations("public.toast");
  const client = await api();
  const path = { params: { path: { token } } };
  if (kind === "show" || kind === "hide") {
    return settle(
      await client.PATCH("/v1/public/referrals/{token}/preferences", {
        ...path,
        body: { ...proof, referrer_can_see_status: kind === "show" },
      }),
      t("saved"),
    );
  }
  if (kind === "withdraw") {
    return settle(
      await client.POST("/v1/public/referrals/{token}/withdraw", {
        ...path,
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: proof,
      }),
      t("withdrawn"),
    );
  }
  return settle(
    await client.POST("/v1/public/referrals/{token}/data-request", {
      ...path,
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: { ...proof, kind },
    }),
    t(kind === "export" ? "exported" : "erased"),
  );
}

export async function joinProgram(
  form: FormData,
): Promise<ActionResult<{ org_id: string; programs_to_accept: string[] }>> {
  const t = await getTranslations("public.toast");
  const result = await (
    await api()
  ).POST("/v1/members/join", {
    headers: idempotency(form),
    body: { token: text(form, "token") ?? "" },
  });
  return settle(result, t("joined"));
}
