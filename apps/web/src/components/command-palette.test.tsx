import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CommandField, CommandPalette, CopilotStrip, copilotHref, suggestionsFor } from "@/components/command-palette";

const LINKS = [
  { href: "/dashboard", label: "Today" },
  { href: "/new-hires", label: "New hires" },
  { href: "/reports", label: "Reports" },
];
const CORE = "http://core.localhost:8080/copilot";
const REVIEW = `${CORE}?org=org_sample&lang=en&playbook=moaref_roles`;

describe("CommandPalette", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("opens with Ctrl+K and jumps to the page the person typed", () => {
    const go = vi.fn();
    render(<CommandPalette product="moaref" locale="en" links={LINKS} onNavigate={go} />);
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const dialog = screen.getByRole("dialog");
    const input = within(dialog).getByRole("combobox");
    expect(within(dialog).getAllByRole("option")).toHaveLength(3);
    fireEvent.change(input, { target: { value: "rep" } });
    expect(within(dialog).getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });
    expect(go).toHaveBeenCalledWith("/reports");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("only offers pages outside the Resana Hire Stack", () => {
    render(<CommandPalette product="moaref" locale="en" links={LINKS} />);
    fireEvent.keyDown(window, { key: "k", metaKey: true });
    const kinds = screen.getAllByRole("option").map((option) => option.getAttribute("data-kind"));
    expect(new Set(kinds)).toEqual(new Set(["link"]));
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "zzz" } });
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    expect(screen.getByText("Nothing matches. Try another word.")).toBeInTheDocument();
  });

  it.each(["en", "fa"] as const)("opens a scoped workflow and keeps free text local in %s", (locale) => {
    const open = vi.spyOn(window, "open").mockImplementation(() => null);
    render(<CommandPalette url={`${REVIEW}&guidance=actions`} product="moaref" locale={locale} links={LINKS} />);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const input = screen.getByRole("combobox");
    const group = screen.getByRole("group", { name: locale === "fa" ? "گردش‌های دستیار" : "Assistant workflows" });
    expect(within(group).getAllByRole("option")).toHaveLength(3);
    fireEvent.change(input, { target: { value: "synthetic-private@example.invalid" } });
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    fireEvent.keyDown(input, { key: "Enter" });
    expect(open).not.toHaveBeenCalled();
    fireEvent.change(input, { target: { value: locale === "fa" ? "ریسک" : "Risks" } });
    expect(screen.getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });
    expect(open).toHaveBeenCalledWith(
      `${REVIEW.replace("lang=en", "lang=" + locale)}&guidance=risks`,
      "_blank",
      "noopener,noreferrer",
    );
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it.each([CORE, CORE + "?org=invalid&playbook=moaref_roles", REVIEW + "#private"])(
    "requires the verified workspace context before offering an external workflow",
    (url) => {
      render(<CommandPalette url={url} product="moaref" locale="en" links={LINKS} />);
      fireEvent.keyDown(window, { key: "k", ctrlKey: true });
      expect(screen.getAllByRole("option").map((item) => item.dataset.kind)).toEqual(["link", "link", "link"]);
    },
  );

  it("keeps matching pages ahead of workflows and supports arrow-key selection", () => {
    const go = vi.fn();
    const open = vi.spyOn(window, "open").mockImplementation(() => null);
    render(
      <CommandPalette
        url={REVIEW}
        product="moaref"
        locale="en"
        links={[{ href: "/reports", label: "Team reports" }]}
        onNavigate={go}
      />,
    );
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const input = screen.getByRole("combobox");
    fireEvent.change(input, { target: { value: "team" } });
    const options = screen.getAllByRole("option");
    expect(options.map((option) => option.getAttribute("data-kind"))).toEqual(["link", "ask"]);
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(screen.getAllByRole("option")[1]?.getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(input, { key: "ArrowDown" });
    fireEvent.keyDown(input, { key: "ArrowUp" });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(open).toHaveBeenCalledWith(`${REVIEW}&guidance=handover`, "_blank", "noopener,noreferrer");
    expect(go).not.toHaveBeenCalled();
  });

  it("closes on Escape and gives the focus back", () => {
    render(
      <>
        <CommandField locale="en" copilot={false} />
        <CommandPalette product="moaref" locale="en" links={LINKS} />
      </>,
    );
    const field = screen.getByRole("button", { name: "Jump to a page…" });
    field.focus();
    fireEvent.click(field);
    expect(screen.getByRole("combobox")).toHaveFocus();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(field).toHaveFocus();
  });

  it("speaks Persian and lays the menu out right to left", () => {
    render(
      <CommandPalette
        url={CORE}
        product="moaref"
        locale="fa"
        inPlace
        links={[{ href: "/reports", label: "گزارش‌ها" }]}
      />,
    );
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const dialog = screen.getByRole("dialog", { name: "فهرست فرمان‌ها" });
    expect(dialog).toHaveAttribute("dir", "rtl");
    expect(within(dialog).getByRole("group", { name: "از دستیار رسانا بپرسید" })).toBeInTheDocument();
    expect(within(dialog).getByRole("group", { name: "برو به" })).toBeInTheDocument();
  });

  it("builds the link to Core's copilot", () => {
    expect(copilotHref("https://core.example.com/copilot", "moaref", "fa", " Who starts? ")).toBe(
      "https://core.example.com/copilot?from=moaref&lang=fa",
    );
    expect(copilotHref("https://core.example.com/copilot", "moaref", "en", "  ")).toBe(
      "https://core.example.com/copilot?from=moaref&lang=en",
    );
  });
  it("offers questions about the page the person is on", () => {
    expect(suggestionsFor("moaref", "en", "/referrals")[0]).toBe(
      "Which referrals have waited more than a week for a decision?",
    );
    expect(suggestionsFor("moaref", "en", "/settings")).toHaveLength(3);
    expect(suggestionsFor("moaref", "fa", "/referrals")).toHaveLength(3);
    render(<CommandPalette url={CORE} product="moaref" locale="en" links={[]} pathname="/referrals" inPlace />);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(within(screen.getByRole("dialog")).getAllByRole("option")[0]).toHaveTextContent(
      "Which referrals have waited more than a week for a decision?",
    );
  });

  it("puts Copilot's questions for the page one click away in the strip", () => {
    render(<CopilotStrip url={REVIEW} product="moaref" locale="en" pathname="/referrals" />);
    const links = within(screen.getByRole("navigation", { name: "Copilot suggests" })).getAllByRole("link");
    expect(links).toHaveLength(3);
    expect(links[0]).toHaveAttribute("href", `${REVIEW}&guidance=actions`);
  });

  it("asks in place when the Copilot dock is on the page", () => {
    const asked = vi.fn();
    const opened = vi.spyOn(window, "open").mockImplementation(() => null);
    const onAsk = (event: Event) => asked((event as CustomEvent).detail);
    window.addEventListener("resana:copilot-ask", onAsk);
    render(<CommandPalette url={CORE} product="moaref" locale="en" links={[]} pathname="/referrals" inPlace />);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    fireEvent.keyDown(within(screen.getByRole("dialog")).getByRole("combobox"), { key: "Enter" });
    expect(asked).toHaveBeenCalledWith({ goal: suggestionsFor("moaref", "en", "/referrals")[0] });
    expect(opened).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    window.removeEventListener("resana:copilot-ask", onAsk);
    opened.mockRestore();
  });

  it("briefs the page and asks from the strip without leaving it", () => {
    const asked = vi.fn();
    const onAsk = (event: Event) => asked((event as CustomEvent).detail);
    window.addEventListener("resana:copilot-ask", onAsk);
    render(<CopilotStrip url={CORE} product="moaref" locale="en" pathname="/referrals" inPlace />);
    const strip = screen.getByRole("navigation", { name: "Copilot suggests" });
    expect(within(strip).queryByRole("link")).not.toBeInTheDocument();
    const chips = within(strip).getAllByRole("button");
    expect(chips[0]).toHaveTextContent("Brief me on this page");
    fireEvent.click(chips[0]!);
    fireEvent.click(within(strip).getByRole("button", { name: "Suggestions" }));
    fireEvent.click(within(strip).getByRole("button", { name: suggestionsFor("moaref", "en", "/referrals")[0]! }));
    expect(asked.mock.calls).toEqual([[{ brief: true }], [{ goal: suggestionsFor("moaref", "en", "/referrals")[0] }]]);
    window.removeEventListener("resana:copilot-ask", onAsk);
  });

  it.each(["fa", "en"] as const)("opens suggestions without asking and Escape restores focus in %s", (locale) => {
    const asked = vi.fn();
    window.addEventListener("resana:copilot-ask", asked);
    try {
      render(<CopilotStrip url={CORE} product="moaref" locale={locale} pathname="/referrals" inPlace />);
      const toggle = screen.getByRole("button", { name: locale === "fa" ? "پیشنهادها" : "Suggestions" });
      const list = document.getElementById(toggle.getAttribute("aria-controls")!);
      expect(list).toHaveAttribute("data-expanded", "false");
      fireEvent.click(toggle);
      expect(toggle).toHaveAttribute("aria-expanded", "true");
      const last = within(list!).getAllByRole("button").at(-1)!;
      last.focus();
      fireEvent.keyDown(last, { key: "Escape" });
      expect(toggle).toHaveFocus();
      expect(toggle).toHaveAttribute("aria-expanded", "false");
      expect(list).toHaveAttribute("data-expanded", "false");
      expect(asked).not.toHaveBeenCalled();
    } finally {
      window.removeEventListener("resana:copilot-ask", asked);
    }
  });

  it("leads the top-bar field with Ask Copilot and a question for the page", () => {
    render(<CommandField locale="en" copilot product="moaref" pathname="/referrals" />);
    expect(screen.getByRole("button", { name: /Ask Copilot/ })).toHaveTextContent(
      "Which referrals have waited more than a week for a decision?",
    );
  });
});
