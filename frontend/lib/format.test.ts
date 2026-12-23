import { describe, expect, it } from "vitest";
import { formatInr } from "./format";

describe("formatInr", () => {
  it.each([
    ["24993819.14", "₹2.50 Cr"],
    ["1200000", "₹12.00 L"],
    ["99999.99", "₹99,999.99"],
    ["0", "₹0.00"],
  ])("shows %s as %s", (value, expected) => {
    expect(formatInr(value)).toBe(expected);
  });

  it("rejects text that is not a number", () => {
    expect(() => formatInr("abc")).toThrow();
  });
});
