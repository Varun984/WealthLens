import { describe, expect, it } from "vitest";
import { splitCitations } from "./citations";

describe("splitCitations", () => {
  it("separates citations from text", () => {
    expect(splitCitations("Volatility is 12% [1]. Equity is 82% [2][3]")).toEqual([
      { text: "Volatility is 12% " },
      { citation: 1 },
      { text: ". Equity is 82% " },
      { citation: 2 },
      { citation: 3 },
    ]);
  });

  it("leaves other brackets alone", () => {
    expect(splitCitations("See [note]")).toEqual([{ text: "See [note]" }]);
  });
});
