"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { flag, idempotency, int, invalidAmount, list, rials, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";
import { ifMatch } from "@/lib/api/server";

type Employment = "full_time" | "part_time" | "contract" | "internship" | "remote";

function fields(form: FormData) {
  return {
    title: text(form, "title") ?? "",
    department: text(form, "department") ?? null,
    city: text(form, "city") ?? null,
    remote: flag(form, "remote"),
    employment_type: (text(form, "employment_type") ?? "full_time") as Employment,
    summary: text(form, "summary") ?? null,
    details_url: text(form, "details_url") ?? null,
    resume_required: flag(form, "resume_required"),
  };
}

export async function createJob(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("jobs.toast");
  const reward = rials(form, "custom_reward_toman");
  if (reward === null) return invalidAmount("custom_reward_toman");
  const client = await api();
  const request = client.POST("/v1/jobs", {
    headers: idempotency(form),
    body: {
      program_id: text(form, "program_id") ?? "",
      ...fields(form),
      custom_reward: reward === undefined ? null : { amount: reward, currency: "IRR" },
      status: flag(form, "open_now") ? "open" : "draft",
    },
  });
  const result = await request.catch((error: unknown) => {
    if (error instanceof TypeError) return null;
    throw error;
  });
  if (!result) {
    const message = await getTranslations("jobs");
    return { ok: false, error: { status: 503, title: message("saveUnconfirmed") } };
  }
  return settle(result, t("created"));
}

export async function updateJob(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("jobs.toast");
  const result = await (
    await api()
  ).PATCH("/v1/jobs/{job_id}", {
    params: { path: { job_id: text(form, "job_id") ?? "" } },
    headers: ifMatch(int(form, "version") ?? 0),
    body: fields(form),
  });
  return settle(result, t("saved"));
}

export async function setJobStatus(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("jobs.toast");
  const status = text(form, "status") as "open" | "paused" | "closed";
  const result = await (
    await api()
  ).PATCH("/v1/jobs/{job_id}", {
    params: { path: { job_id: text(form, "job_id") ?? "" } },
    headers: ifMatch(int(form, "version") ?? 0),
    body: { status },
  });
  return settle(result, t(status));
}

export async function bulkJobs(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("jobs.toast");
  const result = await (
    await api()
  ).POST("/v1/jobs/bulk", {
    headers: idempotency(form),
    body: {
      job_ids: list(form, "job_ids"),
      action: (text(form, "action") ?? "pause") as "close" | "pause" | "open",
      preview: false,
    },
  });
  return settle(result, t("bulk"));
}

export async function importSuggestions(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("jobs.toast");
  const source = text(form, "source");
  const program = text(form, "program_id");
  const ids = list(form, "suggestion_ids");
  const versions = Object.fromEntries(ids.map((id) => [id, Number(text(form, `revision_${id}`))]));
  if (
    (source !== "kadr" && source !== "core" && source !== "fori") ||
    !program ||
    !ids.length ||
    new Set(ids).size !== ids.length ||
    !ids.every((id) => Number.isSafeInteger(versions[id]) && versions[id]! > 0)
  ) {
    return { ok: false, error: { status: 422, title: t("chooseSuggestions") } };
  }
  const result = await (
    await api()
  ).POST("/v1/jobs/import", {
    headers: idempotency(form),
    body: {
      source,
      program_id: program,
      suggestion_ids: ids,
      suggestion_versions: versions,
      dry_run: false,
    },
  });
  return settle(result, t("imported"));
}
