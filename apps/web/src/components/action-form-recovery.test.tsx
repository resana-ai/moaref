import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import en from "@/i18n/messages/en.json";
import fa from "@/i18n/messages/fa.json";
import type { ActionResult, FormAction } from "@/lib/action-result";
import { renderUI } from "@/test/intl";
import { ActionForm, SubmitButton } from "./action-form";
import { Toggle } from "./fields";

function mount(action: FormAction, locale: "fa" | "en") {
  const copy = (locale === "fa" ? fa : en).jobs;
  renderUI(
    <ActionForm
      action={action}
      recovery={{
        href: locale === "fa" ? "/jobs" : "/en/jobs",
        unconfirmed: copy.saveUnconfirmed,
        changed: copy.saveChanged,
        review: copy.checkJobs,
        separate: copy.newAttempt,
      }}
    >
      <input name="title" aria-label="title" />
      <Toggle name="open_now" label={copy.form.openNow} defaultChecked />
      <Toggle name="remote" label={copy.form.remote} />
      <SubmitButton>{copy.create}</SubmitButton>
    </ActionForm>,
    locale,
  );
  const field = screen.getByRole("textbox");
  const submit = screen.getByRole("button", { name: copy.create });
  fireEvent.change(field, { target: { value: "Private role" } });
  return { field, submit, copy };
}

describe("Job creation after a missing acknowledgement", () => {
  it.each(["en", "fa"] as const)("keeps the same attempt until a confirmed response in %s", async (locale) => {
    const keys: FormDataEntryValue[] = [];
    const choices: boolean[][] = [];
    const post = vi.fn(async (form: FormData): Promise<ActionResult> => {
      keys.push(form.get("_idem")!);
      choices.push([form.has("open_now"), form.has("remote")]);
      if (keys.length === 1) throw new TypeError("internal address");
      return { ok: true };
    });
    const { field, submit, copy } = mount(post, locale);
    const publish = screen.getByRole("switch", { name: copy.form.openNow });
    const remote = screen.getByRole("switch", { name: copy.form.remote });
    fireEvent.click(publish);
    fireEvent.click(remote);
    fireEvent.click(submit);
    await screen.findByText(copy.saveUnconfirmed);
    await waitFor(() => expect(submit).toBeEnabled());
    expect(publish).not.toBeChecked();
    expect(remote).toBeChecked();
    expect(screen.queryByText("internal address")).toBeNull();
    expect(field).toHaveValue("Private role");
    const link = screen.getByRole("link", { name: copy.checkJobs });
    expect(link).toHaveAttribute("rel", "noreferrer");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link.getAttribute("href")).not.toContain("Private");
    fireEvent.click(submit);
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByText(copy.saveUnconfirmed)).toBeNull());
    await waitFor(() => expect(submit).toBeEnabled());
    expect(keys[1]).toEqual(keys[0]);
    expect(choices).toEqual([
      [false, true],
      [false, true],
    ]);
    fireEvent.change(field, { target: { value: "Another role" } });
    fireEvent.click(submit);
    await waitFor(() => expect(post).toHaveBeenCalledTimes(3));
    expect(keys[2]).not.toEqual(keys[1]);
    await waitFor(() => expect(submit).toBeEnabled());
  });

  it("prevents sending changed details with the original key", async () => {
    const sent: FormData[] = [];
    const { field, submit, copy } = mount(async (form) => {
      sent.push(form);
      return { ok: false, error: { status: 503, title: "Unavailable" } };
    }, "fa");
    fireEvent.click(submit);
    await screen.findByText(copy.saveUnconfirmed);
    await waitFor(() => expect(submit).toBeEnabled());
    fireEvent.change(field, { target: { value: "Separate role" } });
    fireEvent.click(submit);
    await screen.findByText(copy.saveChanged);
    expect(sent).toHaveLength(1);
    expect(field).toHaveValue("Separate role");
    const separate = screen.getByRole("button", { name: copy.newAttempt });
    await waitFor(() => expect(separate).toBeEnabled());
    fireEvent.click(separate);
    await waitFor(() => expect(screen.queryByText(copy.saveChanged)).toBeNull());
    await waitFor(() => expect(submit).toBeEnabled());
    expect(sent).toHaveLength(1);
    fireEvent.click(submit);
    await waitFor(() => expect(sent).toHaveLength(2));
    await screen.findByText(copy.saveUnconfirmed);
    await waitFor(() => expect(submit).toBeEnabled());
    expect(sent[1]!.get("_idem")).not.toEqual(sent[0]!.get("_idem"));
  });
});
