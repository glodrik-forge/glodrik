import { describe, expect, it } from "vitest";
import { parseRecipients } from "./pages/Notifications";

describe("notifier recipients", () => {
  it("reads addresses one per line or with commas", () => {
    expect(parseRecipients("a@example.com\nb@example.com, a@example.com")).toEqual(["a@example.com", "b@example.com"]);
    expect(parseRecipients("")).toEqual([]);
    expect(parseRecipients("a@example.com, nope")).toBeNull();
  });
});
