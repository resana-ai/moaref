import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Toaster } from "@resana/ui/toast";
import type { ReactElement } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import type { ActionResult } from "@/lib/action-result";
import { MESSAGES, renderUI } from "@/test/intl";
import { ActionButton, ActionForm, SubmitButton, useDebounced } from "./action-form";
import { Check, SelectField, TextareaField, TextField, Toggle } from "./fields";
import { FormDialog } from "./form-dialog";
import { Markdown } from "./markdown";
import { FlagBadges, StatusBadge } from "./status";

/**
 * Client components with the real providers and the real Toaster; a server action is a plain
 * function that records the forms it got. Components that navigate or call server actions
 * (filters, links, the shells, exports, CSV imports) run against the compose stack in e2e/.
 */
const fa = MESSAGES.fa;

function recorder<T>(answer: ActionResult<T> | ((form: FormData) => ActionResult<T>)) {
  const seen: FormData[] = [];
  const action = async (form: FormData): Promise<ActionResult<T>> => {
    seen.push(form);
    return typeof answer === "function" ? answer(form) : answer;
  };
  return { action, seen };
}

const withToaster = (ui: ReactElement) =>
  renderUI(
    <>
      {ui}
      <Toaster />
    </>,
  );

beforeEach(() => {
  // Radix Select and Dialog ask jsdom for what browsers have
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.scrollIntoView ??= () => {};
});

describe("ActionForm", () => {
  it("submits, toasts the outcome, keeps a stable idempotency key and resets", async () => {
    const { action, seen } = recorder({ ok: true, message: "آگهی ثبت شد" });
    const succeeded: unknown[] = [];
    withToaster(
      <ActionForm action={action} onSuccess={(result) => succeeded.push(result)} reset aria-label="فرم">
        <TextField name="title" label="عنوان" />
        <SubmitButton>ارسال</SubmitButton>
      </ActionForm>,
    );
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("عنوان"), "انباردار");
    await user.click(screen.getByRole("button", { name: "ارسال" }));
    expect(await screen.findByText("آگهی ثبت شد")).toBeInTheDocument();
    expect(succeeded).toHaveLength(1);
    expect(seen[0]?.get("title")).toBe("انباردار");
    const key = String(seen[0]?.get("_idem"));
    expect(key).toMatch(/^[0-9a-f-]{36}$/);
    await waitFor(() => expect(screen.getByLabelText("عنوان")).toHaveValue(""));
    await user.click(screen.getByRole("button", { name: "ارسال" }));
    await waitFor(() => expect(seen).toHaveLength(2));
    expect(seen[1]?.get("_idem")).not.toBe(key); // a new key once the first one succeeded
  });

  it("keeps the key and shows the API's message next to the field it rejected", async () => {
    const { action, seen } = recorder({
      ok: false,
      error: { status: 422, title: "ورودی نامعتبر", fields: { mobile: "شماره درست نیست" } },
    });
    withToaster(
      <ActionForm action={action}>
        <TextField name="mobile" label="موبایل" ltr />
        <TextareaField name="note" label="یادداشت" />
        <SelectField name="kind" label="نوع" placeholder="—" options={[{ value: "a", label: "الف" }]} />
        <Toggle name="on" label="روشن" />
        <Check name="c" label="تیک" value="1" />
        <SubmitButton>ارسال</SubmitButton>
      </ActionForm>,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "ارسال" }));
    expect(await screen.findByText("شماره درست نیست")).toBeInTheDocument();
    expect(screen.getAllByText("ورودی نامعتبر")).toHaveLength(1); // shown in place, not toasted too
    await user.click(screen.getByRole("button", { name: "ارسال" }));
    await waitFor(() => expect(seen).toHaveLength(2));
    expect(seen[1]?.get("_idem")).toBe(seen[0]?.get("_idem")); // a retry is the same request
  });

  it("toasts a refusal that names no field", async () => {
    const { action } = recorder({ ok: false, error: { status: 403, title: "ممنوع", detail: "تفکیک وظایف" } });
    withToaster(
      <ActionForm action={action} success="ok">
        <SubmitButton>ارسال</SubmitButton>
      </ActionForm>,
    );
    await userEvent.setup().click(screen.getByRole("button", { name: "ارسال" }));
    expect(await screen.findByText("ممنوع")).toBeInTheDocument();
    expect(screen.getByText("تفکیک وظایف")).toBeInTheDocument();
  });
});

describe("ActionButton", () => {
  it("runs at once without a confirmation", async () => {
    const { action, seen } = recorder((form) => ({ ok: true, message: `id=${form.get("id")}` }));
    withToaster(
      <ActionButton action={action} fields={{ id: "rwd_1" }}>
        تأیید
      </ActionButton>,
    );
    await userEvent.setup().click(screen.getByRole("button", { name: "تأیید" }));
    expect(await screen.findByText("id=rwd_1")).toBeInTheDocument();
    expect(String(seen[0]?.get("_idem"))).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("asks first when a confirmation is given", async () => {
    const { action, seen } = recorder({ ok: true });
    withToaster(
      <ActionButton
        action={action}
        success="حذف انجام شد"
        confirm={{ title: "مطمئنید؟", label: "بله", tone: "danger" }}
      >
        حذف
      </ActionButton>,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "حذف" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).getByText("مطمئنید؟")).toBeInTheDocument();
    expect(seen).toHaveLength(0);
    await user.click(within(dialog).getByRole("button", { name: "بله" }));
    expect(await screen.findByText("حذف انجام شد")).toBeInTheDocument();
    expect(seen).toHaveLength(1);
  });
});

describe("FormDialog", () => {
  it("posts hidden fields with the form and closes on success", async () => {
    const { action, seen } = recorder({ ok: true });
    renderUI(
      <FormDialog
        trigger="رد"
        title="رد پاداش"
        description="دلیل لازم است"
        action={action}
        fields={{ reward_id: "rwd_9" }}
        submitLabel="ثبت"
      >
        <TextareaField name="reason" label="دلیل" required />
      </FormDialog>,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "رد" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText(/دلیل/), "قانون");
    await user.click(within(dialog).getByRole("button", { name: "ثبت" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(seen[0]?.get("reward_id")).toBe("rwd_9");
    expect(seen[0]?.get("reason")).toBe("قانون");
  });
});

describe("useDebounced", () => {
  it("passes a value on once it has stopped changing", async () => {
    const seen: string[] = [];
    function Probe({ value }: { value: string }) {
      seen.push(useDebounced(value, 50));
      return null;
    }
    const view = render(<Probe value="a" />);
    view.rerender(<Probe value="ab" />);
    view.rerender(<Probe value="abc" />);
    expect(seen.at(-1)).toBe("a");
    await waitFor(() => expect(seen.at(-1)).toBe("abc"));
    expect(seen).not.toContain("ab"); // the value in between never got through
  });
});

describe("status and text", () => {
  it("labels statuses and flags in Persian", () => {
    renderUI(
      <>
        <StatusBadge kind="referral" value="interviewing" />
        <StatusBadge kind="reward" value="mystery" />
        <StatusBadge kind="job" value={null} />
        <StatusBadge kind="delivery" value="job_closed" />
        <FlagBadges flags={["family", "unknown_flag"]} />
        <FlagBadges flags={[]} />
      </>,
    );
    expect(screen.getByText(fa.status.referral.interviewing)).toBeInTheDocument();
    expect(screen.getByText("mystery")).toBeInTheDocument();
    expect(screen.getByText(fa.status.delivery.job_closed)).toBeInTheDocument();
    expect(screen.getByText(fa.status.flag.family)).toBeInTheDocument();
    expect(screen.getByText("unknown_flag")).toBeInTheDocument();
  });

  it("renders the terms Markdown subset without raw HTML", () => {
    const { container } = renderUI(
      <Markdown text={"# قوانین\n\n## بخش\n- **پاداش** پس از آزمایشی\n1. اولین معرف\n\nمتن <script>x</script>"} />,
    );
    expect(screen.getByRole("heading", { level: 3 })).toHaveTextContent("قوانین");
    expect(screen.getByRole("heading", { level: 4 })).toHaveTextContent("بخش");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(container.querySelector("strong")).toHaveTextContent("پاداش");
    expect(container.querySelector("script")).toBeNull();
  });
});
