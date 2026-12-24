import { describe, expect, it } from "vitest";
import { assetClassName, datesInText, formatDate, formatInr, formatPercent, formatRupees } from "./format";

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

it.each([
  [79014.2, "₹79,014"],
  [-5663.4, "-₹5,663"],
  [-108822, "-₹1.09 L"],
])("shows %s in whole rupees as %s", (value, expected) => {
  expect(formatRupees(value)).toBe(expected);
});

it("formats fractions as percentages", () => {
  expect(formatPercent(0.1213)).toBe("12.1%");
  expect(formatPercent(0.01076, 2)).toBe("1.08%");
});

it("formats dates without shifting the day", () => {
  expect(formatDate("2026-12-22")).toBe("22 Dec 2026");
});

it("names asset classes and passes unknown ones through", () => {
  expect(assetClassName("us_equity")).toBe("US equity");
  expect(assetClassName("art")).toBe("art");
});

it("rewrites dates inside a sentence", () => {
  expect(datesInText("From 2026-06-15: 1%.")).toBe("From 15 Jun 2026: 1%.");
});
