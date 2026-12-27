import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderUI } from "@/test/intl";
import { SuggestionChoice } from "./suggestion-choice";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("@/i18n/navigation", () => ({ useRouter: () => ({ refresh }) }));
const programs = [
  { id: "a", name: "Studio" },
  { id: "b", name: "Engineering" },
];
const suggestions = [
  { id: "one", source: "kadr", title: "First suggestion", version: 2 },
  { id: "two", source: "fori", title: "Second suggestion", version: 5 },
];

describe("Draft import", () => {
  it.each(["fa", "en"] as const)("requires an explicit program and pins a single source in %s", async (locale) => {
    const send = vi.fn(async (_: FormData) => ({ ok: true as const }));
    renderUI(<SuggestionChoice action={send} programs={programs} suggestions={suggestions} />, locale);
    const [first, second] = screen.getAllByRole("checkbox");
    const button = screen.getByRole("button");
    const combo = screen.getByRole("combobox");
    expect(combo).toHaveValue("");
    expect(first).not.toBeChecked();
    expect(button).toBeDisabled();
    fireEvent.click(first!);
    expect(second).toBeDisabled();
    expect(button).toBeDisabled();
    fireEvent.click(first!);
    expect(second).not.toBeDisabled();
    fireEvent.click(second!);
    fireEvent.change(combo, { target: { value: "b" } });
    expect(send).not.toHaveBeenCalled();
    fireEvent.click(button);
    await waitFor(() => expect(send).toHaveBeenCalledTimes(1));
    const sent = send.mock.calls[0]![0];
    expect(sent.get("program_id")).toBe("b");
    expect(sent.getAll("suggestion_ids")).toEqual(["two"]);
    expect(sent.get("source")).toBe("fori");
    expect(sent.get("revision_two")).toBe("5");
    expect(sent.has("revision_one")).toBe(false);
    await waitFor(() => expect(second).not.toBeChecked());
  });

  it("stops resubmission on a stale review and offers a refresh", async () => {
    const send = vi.fn(async () => ({ ok: false as const, error: { status: 409, title: "Changed elsewhere" } }));
    renderUI(<SuggestionChoice action={send} programs={programs} suggestions={suggestions} />, "en");
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "a" } });
    fireEvent.click(screen.getAllByRole("checkbox")[0]!);
    fireEvent.click(screen.getByRole("button"));
    const retry = await screen.findByRole("button", { name: "Refresh list" });
    expect(screen.queryByRole("button", { name: "Create drafts" })).toBeNull();
    expect(screen.getByRole("combobox")).toBeDisabled();
    fireEvent.click(retry);
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledTimes(1);
  });
});
