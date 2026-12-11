import { describe, expect, it } from "vitest";
import { attachmentMap } from "./ports";

describe("editor atom maps", () => {
  it("chooses an unused map independent of atom order", () => {
    expect(attachmentMap(0, [3, 0, 1])).toBe(2);
    expect(attachmentMap(0, [1, 3, 0])).toBe(2);
  });

  it("preserves an existing unique map", () => {
    expect(attachmentMap(4, [0, 4, 3])).toBe(4);
  });

  it("rejects a pre-existing ambiguous map", () => {
    expect(() => attachmentMap(4, [4, 0, 4])).toThrow("must be unique");
  });
});
