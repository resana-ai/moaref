import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Hits } from "./record-picker";

vi.mock("next-intl", async (original) => ({
  ...(await original<typeof import("next-intl")>()),
  useLocale: () => "en",
}));
const { RecordPicker } = await import("./record-picker");

const rows = Array.from({ length: 150 }, (_, n) => ({ id: `r${n}`, label: `Record ${n}` }));
const search = vi.fn((words: string): Promise<Hits> => {
  const found = rows.filter((row) => row.label.includes(words));
  return Promise.resolve({ items: found.slice(0, 20), total: found.length });
});

describe("RecordPicker", () => {
  it("finds an entry far behind the first ones and sends its id", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    const { container } = render(
      <RecordPicker label="Job" placeholder="All jobs" name="job" search={search} onPick={onPick} />,
    );
    await user.click(screen.getByRole("combobox", { name: "Job" }));
    await screen.findByText("20 of 150. Type to find the others.");
    await user.type(screen.getByRole("combobox"), "Record 149");
    await screen.findByText("1 of 1. Type to find the others.");
    await user.keyboard("{ArrowDown}{Enter}");
    expect(onPick).toHaveBeenCalledWith({ id: "r149", label: "Record 149" });
    expect(container.querySelector<HTMLInputElement>('input[name="job"]')?.value).toBe("r149");
    expect(screen.getByRole("combobox")).toHaveValue("Record 149");
  });

  it("always lists the chosen entry and lets it go", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    render(
      <RecordPicker
        label="Job"
        placeholder="All jobs"
        selected={{ id: "r140", label: "Record 140" }}
        search={search}
        onPick={onPick}
      />,
    );
    await user.click(screen.getByRole("combobox"));
    await waitFor(() => expect(screen.getAllByRole("option")).toHaveLength(21));
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Record 140");
    await user.type(screen.getByRole("combobox"), "nothing like it");
    await screen.findByText("Nothing found. Try another word.");
    expect(screen.getAllByRole("option")).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Clear the choice: Job" }));
    expect(onPick).toHaveBeenLastCalledWith(null);
  });

  it("ignores an older answer that comes late and says when the search fails", async () => {
    const user = userEvent.setup();
    let late: (hits: Hits) => void = () => {};
    const slow = vi.fn((words: string): Promise<Hits> => {
      if (!words) return new Promise((done) => (late = done));
      if (words === "bad") return Promise.reject(new Error("away"));
      return Promise.resolve({ items: [{ id: "new", label: "Newer" }], total: 1 });
    });
    render(<RecordPicker label="Job" placeholder="All jobs" search={slow} />);
    await user.click(screen.getByRole("combobox"));
    await waitFor(() => expect(slow).toHaveBeenCalledWith(""));
    await user.type(screen.getByRole("combobox"), "n");
    await screen.findByText("Newer");
    late({ items: [{ id: "old", label: "Older" }], total: 1 });
    await Promise.resolve();
    expect(screen.queryByText("Older")).toBeNull();
    await user.clear(screen.getByRole("combobox"));
    await user.type(screen.getByRole("combobox"), "bad");
    await screen.findByText("The search did not work. Type again.");
  });
});
