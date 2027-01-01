"use server";

import { getTranslations } from "next-intl/server";
import type { ActionResult } from "@/lib/action-result";
import { flag, idempotency, int, invalidAmount, list, rials, settle, text } from "@/lib/actions";
import { api } from "@/lib/api/client";
import { ifMatch } from "@/lib/api/server";

type Exclusion = "job_recruiter" | "hiring_manager";
type Policy = "pay" | "void" | "hr_decides";
type Visibility = "hr_only" | "hiring_team";

const program = (form: FormData) => ({ params: { path: { program_id: text(form, "program_id") ?? "" } } });

function settings(form: FormData) {
  return {
    exclusions: list(form, "exclusions") as Exclusion[],
    ownership_days: int(form, "ownership_days") ?? 365,
    left_referrer_policy: (text(form, "left_referrer_policy") ?? "hr_decides") as Policy,
    referrer_visibility: (text(form, "referrer_visibility") ?? "hr_only") as Visibility,
    direct_referral_enabled: flag(form, "direct_referral_enabled"),
    leaderboard_enabled: flag(form, "leaderboard_enabled"),
    panel_exclusion_attested: flag(form, "panel_exclusion_attested"),
    link_carry_over: flag(form, "link_carry_over"),
  };
}

export async function createProgram(form: FormData): Promise<ActionResult<{ id: string }>> {
  const t = await getTranslations("programs.toast");
  const reward = rials(form, "default_reward_toman");
  if (reward === null) return invalidAmount("default_reward_toman");
  const result = await (
    await api()
  ).POST("/v1/programs", {
    headers: idempotency(form),
    body: {
      name: text(form, "name") ?? "",
      eligible_scope: { all: true, departments: [] },
      ...settings(form),
      default_reward: reward === undefined ? null : { amount: reward, currency: "IRR" },
      default_probation_days: int(form, "default_probation_days") ?? 90,
    },
  });
  return settle(result, t("created"));
}

export async function updateProgram(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("programs.toast");
  const result = await (
    await api()
  ).PATCH("/v1/programs/{program_id}", {
    ...program(form),
    headers: ifMatch(int(form, "version") ?? 0),
    body: { name: text(form, "name") ?? null, ...settings(form) },
  });
  return settle(result, t("saved"));
}

export async function setProgramState(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("programs.toast");
  const client = await api();
  const options = { ...program(form), headers: idempotency(form) };
  const state = text(form, "state");
  const result =
    state === "activate"
      ? await client.POST("/v1/programs/{program_id}/activate", options)
      : state === "pause"
        ? await client.POST("/v1/programs/{program_id}/pause", options)
        : await client.POST("/v1/programs/{program_id}/archive", options);
  return settle(result, t(state === "activate" ? "activated" : state === "pause" ? "paused" : "archived"));
}

export async function duplicateProgram(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("programs.toast");
  const result = await (
    await api()
  ).POST("/v1/programs/{program_id}/duplicate", {
    ...program(form),
    headers: idempotency(form),
    body: { name: text(form, "name") ?? "" },
  });
  return settle(result, t("duplicated"));
}

export async function addRule(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("programs.toast");
  const amount = rials(form, "amount_toman");
  if (amount === null || amount === undefined) return invalidAmount("amount_toman");
  const scope = (text(form, "scope") ?? "default") as "default" | "department" | "job";
  const result = await (
    await api()
  ).POST("/v1/programs/{program_id}/reward-rules", {
    ...program(form),
    headers: idempotency(form),
    body: {
      scope,
      department: scope === "department" ? (text(form, "department") ?? null) : null,
      job_id: scope === "job" ? (text(form, "job_id") ?? null) : null,
      amount: { amount, currency: "IRR" },
      requires_probation: flag(form, "requires_probation"),
      default_probation_days: int(form, "default_probation_days") ?? 90,
      both_employed_required: flag(form, "both_employed_required"),
      points: {
        confirmed: int(form, "points_confirmed") ?? 1,
        interview: int(form, "points_interview") ?? 3,
        hired: int(form, "points_hired") ?? 10,
        passed: int(form, "points_passed") ?? 5,
      },
    },
  });
  return settle(result, t("ruleAdded"));
}

export async function updateRule(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("programs.toast");
  const amount = rials(form, "amount_toman");
  if (amount === null) return invalidAmount("amount_toman");
  const result = await (
    await api()
  ).PATCH("/v1/reward-rules/{rule_id}", {
    params: { path: { rule_id: text(form, "rule_id") ?? "" } },
    headers: ifMatch(int(form, "version") ?? 0),
    body: {
      amount: amount === undefined ? null : { amount, currency: "IRR" },
      default_probation_days: int(form, "default_probation_days") ?? null,
      requires_probation: flag(form, "requires_probation"),
      both_employed_required: flag(form, "both_employed_required"),
    },
  });
  return settle(result, t("ruleSaved"));
}

export async function deleteRule(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("programs.toast");
  const result = await (
    await api()
  ).DELETE("/v1/reward-rules/{rule_id}", {
    params: { path: { rule_id: text(form, "rule_id") ?? "" } },
  });
  return settle(result, t("ruleDeleted"));
}

export async function publishTerms(form: FormData): Promise<ActionResult> {
  const t = await getTranslations("programs.toast");
  const result = await (
    await api()
  ).POST("/v1/programs/{program_id}/terms", {
    ...program(form),
    headers: idempotency(form),
    body: {
      body_md: text(form, "body_md") ?? "",
      change_summary: text(form, "change_summary") ?? null,
      requires_reacceptance: flag(form, "requires_reacceptance"),
    },
  });
  return settle(result, t("published"));
}
