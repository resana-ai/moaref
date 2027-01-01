import { beforeEach, expect, it, vi } from "vitest";
import { readToman } from "@/lib/toman";
import { createCampaign } from "./campaigns/actions";
import { createJob } from "./jobs/actions";
import { addRule, createProgram, updateProgram, updateRule } from "./programs/actions";
import { editReward } from "./rewards/actions";

const send = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/client", () => ({ api: async () => ({ POST: send, PATCH: send }) }));
vi.mock("next/cache", () => ({ refresh: vi.fn() }));
vi.mock("next-intl/server", () => ({ getTranslations: async () => (key: string) => key }));

beforeEach(() => {
  send.mockReset().mockResolvedValue({ response: new Response(null, { status: 200 }), data: {} });
});

it("preserves an existing department selection when the form changes a program name", async () => {
  const form = new FormData();
  form.set("program_id", "studio");
  form.set("version", "4");
  form.set("name", "Studio hiring");
  await updateProgram(form);
  expect(send).toHaveBeenCalledWith("/v1/programs/{program_id}", {
    params: { path: { program_id: "studio" } },
    headers: { "If-Match": '"4"' },
    body: expect.objectContaining({ name: "Studio hiring" }),
  });
  expect(send.mock.calls[0]![1].body).not.toHaveProperty("eligible_scope");
  await createProgram(form);
  expect(send.mock.calls[1]![1].body.eligible_scope).toEqual({ all: true, departments: [] });
});

it.each([
  ["2.5", 25],
  ["1,234,567.8", 12345678],
  ["۱٬۲۳۴٬۵۶۷٫۸", 12345678],
  ["٤٥٠ ٠٠٠", 4500000],
  ["0", 0],
] as const)("previews and saves %s toman down to the same whole rial", async (value, amount) => {
  const form = new FormData();
  form.set("amount_toman", value);
  form.set("default_probation_days", "75");
  expect(readToman(value)).toBe(amount / 10);
  await updateRule(form);
  expect(send.mock.calls[0]![1].body).toMatchObject({
    amount: { amount, currency: "IRR" },
    default_probation_days: 75,
  });
});

it.each([
  ["program", createProgram, "default_reward_toman"],
  ["new rule", addRule, "amount_toman"],
  ["edited rule", updateRule, "amount_toman"],
  ["reward", editReward, "amount_toman"],
  ["job", createJob, "custom_reward_toman"],
  ["campaign", createCampaign, "bonus_toman"],
] as const)("keeps a malformed %s amount out of the request", async (_, submit, field) => {
  const form = new FormData();
  form.set("starts_on", "2090-01-01");
  form.set("ends_on", "2090-01-02");
  form.set("boost", "bonus");
  for (const value of ["2.35", "۵۰۰ تومان", "1e6", "1,23", "9".repeat(20)]) {
    form.set(field, value);
    const result = await submit(form);
    expect(result).toMatchObject({ ok: false, error: { status: 422, fields: { [field]: expect.any(String) } } });
    expect(readToman(value)).toBe(0);
  }
  expect(send).not.toHaveBeenCalled();
});

it("distinguishes no edit from a zero reward", async () => {
  const form = new FormData();
  form.set("amount_toman", "");
  await updateRule(form);
  expect(send.mock.calls[0]![1].body.amount).toBeNull();
  const invalid = await addRule(form);
  expect(invalid).toMatchObject({ ok: false, error: { status: 422 } });
  expect(send).toHaveBeenCalledTimes(1);
  form.set("amount_toman", "۰");
  await addRule(form);
  expect(send.mock.calls[1]![1].body.amount).toEqual({ amount: 0, currency: "IRR" });
});
