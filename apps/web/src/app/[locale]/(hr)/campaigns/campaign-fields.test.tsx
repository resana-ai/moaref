import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderUI } from "@/test/intl";
import { CampaignFields } from "./campaign-fields";

const programs = [
  { id: "studio", name: "Studio" },
  { id: "field", name: "Field" },
];
const jobs = [
  ...Array.from({ length: 11 }, (_, n) => ({ id: String(n), title: `Designer ${n}`, program_id: "studio" })),
  { id: "only", title: "Installer", program_id: "field" },
];

function campaign(locale: "fa" | "en") {
  const { container } = renderUI(
    <form>
      <CampaignFields
        programs={programs}
        jobs={jobs}
        signs={{ telegram: null, bale: null, email: null, in_app: null }}
      />
    </form>,
    locale,
  );
  return container.querySelector("form")!;
}

describe.each(["en", "fa"] as const)("Campaign edits in %s", (locale) => {
  it("keeps the fixed bonus and multiplier separate and submits only the selected boost", () => {
    const form = campaign(locale);
    const boost = form.querySelector('select[name="boost"]')!;
    const multiplier = form.querySelector('input[name="multiplier"]')!;
    fireEvent.change(multiplier, { target: { value: "1.75" } });
    fireEvent.change(boost, { target: { value: "bonus" } });
    expect(new FormData(form).get("bonus_toman")).toBe("");
    expect(new FormData(form).has("multiplier")).toBe(false);
    fireEvent.input(form.querySelector('input[name="bonus_toman"]')!, { target: { value: "۸۵۰٬۰۰۰" } });
    fireEvent.change(boost, { target: { value: "multiplier" } });
    expect(new FormData(form).get("multiplier")).toBe("1.75");
    expect(new FormData(form).has("bonus_toman")).toBe(false);
    fireEvent.change(boost, { target: { value: "bonus" } });
    expect(new FormData(form).get("bonus_toman")).toBe("۸۵۰٬۰۰۰");
  });

  it("clears the previous job search before switching to a program without a filter", () => {
    const form = campaign(locale);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Designer 2" } });
    const program = form.querySelector('select[name="program_id"]')!;
    fireEvent.change(program, { target: { value: "field" } });
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(screen.getByText("Installer").closest(".hidden")).toBeNull();
    expect(new FormData(form).getAll("job_ids")).toEqual(["only"]);
    fireEvent.change(program, { target: { value: "studio" } });
    expect(screen.getByRole("searchbox")).toHaveValue("");
  });

  it("retains deselections when returning to a program and submits jobs only from that program", () => {
    const form = campaign(locale);
    const program = form.querySelector('select[name="program_id"]')!;
    fireEvent.click(screen.getByRole("checkbox", { name: "Designer 7" }));
    const selected = new FormData(form).getAll("job_ids");
    expect(selected).toHaveLength(10);
    expect(selected).not.toContain("7");
    fireEvent.change(program, { target: { value: "field" } });
    expect(new FormData(form).getAll("job_ids")).toEqual(["only"]);
    fireEvent.change(program, { target: { value: "studio" } });
    expect(new FormData(form).getAll("job_ids")).toEqual(selected);
  });
});
