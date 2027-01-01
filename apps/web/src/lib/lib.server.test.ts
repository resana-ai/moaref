import { describe, expect, it } from "vitest";
import { actionError, flag, idempotency, int, list, rials, settle, text } from "./actions";
import { ApiError, ifMatch, optional, unwrap } from "./api/server";
import { daysAgoIso, todayIso } from "./dates";
import { formatter } from "./format";
import * as roles from "./roles";

const res = (status: number) => new Response(null, { status });

/** What Next's redirect() and notFound() throw: an error whose digest names where it goes. */
function digest(run: () => unknown): string {
  try {
    run();
  } catch (error) {
    return String((error as { digest?: string }).digest);
  }
  throw new Error("expected the call to leave the page");
}

describe("form field helpers", () => {
  it("reads trimmed text, flags, Persian digits, Toman → Rials and lists", () => {
    const data = new FormData();
    data.set("name", "  رضا  ");
    data.set("empty", "   ");
    data.set("on", "on");
    data.set("amount", "۱۵٬۰۰۰٬۰۰۰");
    data.set("arabic", "٣٠");
    data.set("bad", "abc");
    data.append("ids", "a");
    data.append("ids", "");
    data.append("ids", "b");
    expect(text(data, "name")).toBe("رضا");
    expect(text(data, "empty")).toBeUndefined();
    expect(text(data, "missing")).toBeUndefined();
    expect(flag(data, "on")).toBe(true);
    expect(flag(data, "missing")).toBe(false);
    expect(int(data, "amount")).toBe(15_000_000);
    expect(int(data, "arabic")).toBe(30);
    expect(int(data, "bad")).toBeUndefined();
    expect(int(data, "missing")).toBeUndefined();
    expect(rials(data, "amount")).toBe(150_000_000);
    expect(rials(data, "missing")).toBeUndefined();
    expect(list(data, "ids")).toEqual(["a", "b"]);
  });

  it("keeps the rendered Idempotency-Key so a double submit is one request", () => {
    const data = new FormData();
    data.set("_idem", "key-1");
    expect(idempotency(data)).toEqual({ "Idempotency-Key": "key-1" });
    expect(idempotency()["Idempotency-Key"]).toMatch(/^[0-9a-f-]{36}$/);
  });
});

describe("action errors", () => {
  it("keep the API's localized problem and per-field messages", () => {
    const problem = {
      type: "about:blank",
      title: "ورودی نامعتبر",
      status: 422,
      code: "validation_error",
      detail: "dates",
      errors: [{ loc: ["body", "candidate", "mobile"], msg: "شماره درست نیست" }, { msg: "no location" }],
    };
    expect(actionError(422, problem, "مشکلی پیش آمد")).toEqual({
      status: 422,
      title: "ورودی نامعتبر",
      detail: "dates",
      code: "validation_error",
      fields: { mobile: "شماره درست نیست" },
    });
  });

  it("fall back to the generic title when the answer is not a problem", () => {
    expect(actionError(500, "boom", "مشکلی پیش آمد")).toEqual({
      status: 500,
      title: "مشکلی پیش آمد",
      detail: undefined,
      code: undefined,
      fields: undefined,
    });
  });

  it("send a gone session back to sign-in", async () => {
    await expect(settle({ response: res(401) })).rejects.toMatchObject({
      digest: expect.stringContaining("/api/auth/login"),
    });
  });
});

describe("unwrap / optional", () => {
  it("returns data, redirects on 401, 404s on 404 and throws the problem otherwise", () => {
    expect(unwrap({ data: 1, response: res(200) })).toBe(1);
    expect(digest(() => unwrap({ response: res(401) }))).toContain("NEXT_REDIRECT");
    expect(digest(() => unwrap({ response: res(401) }))).toContain("/api/auth/login");
    expect(digest(() => unwrap({ response: res(404) }))).toContain("404");
    const problem = { type: "t", title: "ممنوع", status: 500, code: "x" };
    let thrown: unknown;
    try {
      unwrap({ error: problem, response: res(500) });
    } catch (error) {
      thrown = error;
    }
    expect(thrown).toBeInstanceOf(ApiError);
    expect((thrown as ApiError).problem).toEqual(problem);
    expect((thrown as ApiError).message).toBe("ممنوع");
    expect(() => unwrap({ response: res(502) })).toThrow("API request failed (502)");
    expect(optional({ response: res(403) })).toBeNull();
    expect(optional({ response: res(404) })).toBeNull();
    expect(optional({ data: "ok", response: res(200) })).toBe("ok");
    expect(ifMatch(7)).toEqual({ "If-Match": '"7"' });
  });
});

describe("formatter", () => {
  it("shows the exact number of rials in both the amount and unscaled tile", () => {
    expect(formatter("fa").money({ amount: 12_345 })).toBe("۱٬۲۳۴٫۵ تومان");
    expect(formatter("en").money(12_345)).toBe("1,234.5 Toman");
    expect(formatter("en").moneyStat(5)).toEqual({ value: "0.5", unit: "Toman" });
  });

  it("formats Rials as Toman with Persian digits and Jalali dates", () => {
    const f = formatter("fa");
    expect(f.money({ amount: 150_000_000 })).toBe("۱۵٬۰۰۰٬۰۰۰ تومان");
    expect(f.money(10)).toBe("۱ تومان");
    expect(f.money(null)).toBe("—");
    expect(f.number(1405)).toBe("۱٬۴۰۵");
    expect(f.percent(0.25)).toBe("۲۵٪");
    expect(f.percent(null)).toBe("—");
    expect(f.digits("1405-08")).toBe("۱۴۰۵-۰۸");
    expect(f.days(12.4)).toBe("۱۲");
    expect(f.days(null)).toBe("—");
    expect(f.date("2026-10-22T08:00:00Z")).toContain("۱۴۰۵");
    expect(f.dateLong("2026-10-22T08:00:00Z")).toBe("۳۰ مهر ۱۴۰۵");
    expect(f.dateTime(null)).toBe("—");
    expect(f.dateTime("2026-10-22T08:00:00Z")).toContain("۱۴۰۵");
    expect(f.relative(null)).toBe("—");
    expect(f.relative(new Date(Date.now() - 3 * 86_400_000).toISOString())).toContain("۳");
    expect(formatter("en").money({ amount: 100 })).toBe("10 Toman");
  });

  it("shortens big sums for KPI tiles", () => {
    const f = formatter("fa");
    expect(f.moneyStat({ amount: 255_000_000 })).toEqual({ value: "۲۵٫۵", unit: "میلیون تومان" });
    expect(f.moneyStat(30_000_000_000)).toEqual({ value: "۳", unit: "میلیارد تومان" });
    expect(f.moneyStat(5_000)).toEqual({ value: "۵۰۰", unit: "تومان" });
    expect(f.moneyStat(null)).toEqual({ value: "—" });
    expect(f.factor("2.00")).toBe("۲");
    expect(f.factor("1.50")).toBe("۱٫۵");
    expect(formatter("en").moneyStat({ amount: 150_000_000 })).toEqual({ value: "15", unit: "million Toman" });
  });
});

describe("roles", () => {
  it("maps product relations to what the panel shows", () => {
    const admin = { roles: ["owner", "admin"] };
    const recruiter = { roles: ["recruiter"] };
    const approver = { roles: ["moaref_reward_approver"] };
    const manager = { roles: ["hiring_manager"] };
    const employee = { roles: [], member: { status: "active" } };
    expect(roles.isAdmin(admin)).toBe(true);
    expect(roles.isProgramAdmin(recruiter)).toBe(false);
    expect(roles.isRecruiter(recruiter)).toBe(true);
    expect(roles.isRecruiter(admin)).toBe(true);
    expect(roles.isApprover(approver)).toBe(true);
    expect(roles.isApprover(admin)).toBe(false); // segregation of duties: owners need the relation too
    expect(roles.isManager(manager)).toBe(true);
    expect(roles.isStaff(manager)).toBe(true);
    expect(roles.isStaff(employee)).toBe(false);
    expect(roles.isMember(employee)).toBe(true);
    expect(roles.isMember({ roles: null, member: { status: "invited" } })).toBe(false);
  });
});

describe("dates", () => {
  it("counts days back from today in Tehran", () => {
    const now = new Date("2026-10-22T21:00:00Z"); // already 23 October in Tehran
    expect(todayIso(now)).toBe("2026-10-23");
    expect(daysAgoIso(30, now)).toBe("2026-09-23");
  });
});
