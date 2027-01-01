import "server-only";
import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import type { ActionResult } from "./action-result";
import { isProblem } from "./api/client";
import type { ApiResult } from "./api/server";
import { tomanToRials } from "./toman";

interface Issue {
  loc?: (string | number)[];
  msg?: string;
}

/**
 * Turn an API answer into an {@link ActionResult}: success refreshes the page's server data,
 * a problem keeps its localized title and per-field messages for the form.
 */
export async function settle<T>(result: ApiResult<T>, message?: string): Promise<ActionResult<T>> {
  const { data, error, response } = result;
  if (response.status === 401) redirect("/api/auth/login");
  if (response.ok) {
    refresh();
    return { ok: true, data, message };
  }
  const t = await getTranslations("errors");
  return { ok: false, error: actionError(response.status, error, t("genericTitle")) };
}

type ActionError = Extract<ActionResult, { ok: false }>["error"];

/** The API's problem as the form shows it: its localized title and per-field messages. */
export function actionError(status: number, error: unknown, genericTitle: string): ActionError {
  const problem = isProblem(error) ? error : undefined;
  const fields: Record<string, string> = {};
  const issues = (problem?.errors ?? []) as Issue[];
  for (const issue of issues) {
    const name = issue.loc?.at(-1);
    if (name !== undefined && issue.msg) fields[String(name)] = issue.msg;
  }
  return {
    status,
    title: problem?.title ?? genericTitle,
    detail: problem?.detail,
    code: problem?.code,
    fields: Object.keys(fields).length ? fields : undefined,
  };
}

/** A fresh Idempotency-Key, unless the form sent the one it rendered with (double-submit safe). */
export function idempotency(form?: FormData): { "Idempotency-Key": string } {
  const sent = form?.get("_idem");
  return { "Idempotency-Key": typeof sent === "string" && sent ? sent : crypto.randomUUID() };
}

/** Text field from a form: trimmed, empty → undefined. */
export function text(form: FormData, name: string): string | undefined {
  const value = form.get(name);
  if (typeof value !== "string") return undefined;
  const trimmed = value.trim();
  return trimmed === "" ? undefined : trimmed;
}

/** Checkbox / switch: "on" (or "true") → true. */
export function flag(form: FormData, name: string): boolean {
  const value = form.get(name);
  return value === "on" || value === "true";
}

/** Integer field; Persian and Arabic digits and thousands separators are accepted. */
export function int(form: FormData, name: string): number | undefined {
  const raw = text(form, name);
  if (raw === undefined) return undefined;
  const latin = raw
    .replace(/[۰-۹]/g, (d) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(d)))
    .replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d)))
    .replace(/[,٬\s]/g, "");
  const value = Number(latin);
  return Number.isFinite(value) ? Math.trunc(value) : undefined;
}

/** Leave an empty optional field unset. A malformed amount must stop the edit. */
export function rials(form: FormData, name: string): number | null | undefined {
  const raw = text(form, name);
  return raw === undefined ? undefined : tomanToRials(raw);
}

export async function invalidAmount(name: string): Promise<Extract<ActionResult, { ok: false }>> {
  const t = await getTranslations("errors");
  const title = t("invalidAmount");
  return { ok: false, error: { status: 422, title, fields: { [name]: title } } };
}

export function list(form: FormData, name: string): string[] {
  return form.getAll(name).filter((v): v is string => typeof v === "string" && v !== "");
}
