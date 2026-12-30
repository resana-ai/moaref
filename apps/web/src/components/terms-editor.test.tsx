import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it, vi } from "vitest";
import { TermsEditor } from "@/components/terms-editor";

vi.mock("next-intl", () => ({ useTranslations: () => (key: string) => key }));

afterEach(cleanup);

function editor(published = false) {
  return (
    <TermsEditor initialText="## First draft" hasPublished={published}>
      <div>Current version</div>
      <form>
        <textarea name="body_md" defaultValue="## First draft" />
        <input name="change_summary" aria-label="Summary" />
        <button type="submit">Publish</button>
      </form>
    </TermsEditor>
  );
}

it("prevents edits to streamed form fields until the editor is ready", () => {
  const node = document.createElement("div");
  node.innerHTML = renderToStaticMarkup(editor());
  expect(node.querySelector("textarea")?.matches(":disabled")).toBe(true);
  expect(node.querySelector("button")?.matches(":disabled")).toBe(true);
  render(editor());
  expect(screen.getByRole("button", { name: "Publish" }).matches(":disabled")).toBe(false);
});

it("previews the first version locally using the published Markdown rules", () => {
  render(editor());
  expect(screen.getByRole("heading", { name: "First draft" })).toBeTruthy();
  expect(screen.queryByText("Current version")).toBeNull();
  const body = screen.getByRole("textbox", { name: "" });
  fireEvent.input(body, { target: { value: "# Benefits\n- **Hiring**\n- <i>Rewards</i>" } });
  fireEvent.input(screen.getByLabelText("Summary"), { target: { value: "New draft" } });
  expect(screen.getByRole("heading", { name: "Benefits" })).toBeTruthy();
  expect(screen.getByText("Hiring").tagName).toBe("STRONG");
  expect(screen.getByText("<i>Rewards</i>")).toBeTruthy();
  fireEvent.input(body, { target: { value: "" } });
  expect(screen.getByText("previewEmpty")).toBeTruthy();
});

it("keeps published history separate from subsequent edits", () => {
  render(editor(true));
  fireEvent.input(screen.getByRole("textbox", { name: "" }), { target: { value: "# Revisions" } });
  expect(screen.getByText("Current version")).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Revisions" })).toBeNull();
});
