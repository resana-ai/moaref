import { describe, expect, it } from "vitest";
import { copilotOwner } from "./copilot-owner";

describe("copilotOwner", () => {
  const me = {
    id: "account-1",
    name: "Sam",
    org_id: "org-1",
    scopes: ["read", "write"],
    relations: ["hiring"],
    roles: ["manager"],
  };

  it("keeps the same conversation on a rename or reordered scopes", () => {
    const renamed = { ...me, name: "Samuel", scopes: ["write", "read"] };
    expect(copilotOwner(renamed)).toBe(copilotOwner(me));
    expect(copilotOwner(me)).not.toContain(me.name);
  });

  it.each([
    { id: "account-2" },
    { org_id: "org-2" },
    { org_id: null },
    { scopes: ["read"] },
    { roles: [] },
    { relations: [] },
  ])("starts a separate conversation after a change to %o", (change) =>
    expect(copilotOwner({ ...me, ...change })).not.toBe(copilotOwner(me)),
  );
});
