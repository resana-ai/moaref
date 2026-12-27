import { describe, expect, it } from "vitest";
import { invalidPageToken } from "./directory-errors";

describe("Job suggestion recovery", () => {
  it("retains filters after an invalid or overlong cursor", () => {
    expect(invalidPageToken({ code: "invalid_cursor" })).toBe(true);
    expect(invalidPageToken({ errors: [{ loc: ["query", "cursor"] }] })).toBe(true);
  });

  it("asks to clear invalid filters independently of the cursor", () => {
    expect(invalidPageToken(undefined)).toBe(false);
    expect(invalidPageToken({ errors: [] })).toBe(false);
    expect(invalidPageToken({ errors: [{ loc: ["query", "source"] }, { loc: ["query", "cursor"] }] })).toBe(false);
    expect(invalidPageToken({ errors: [{ loc: ["body", "cursor"] }] })).toBe(false);
  });
});
