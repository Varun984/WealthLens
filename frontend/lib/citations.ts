export type Piece = { text: string } | { citation: number };

/** "Volatility is 12% [1]." becomes text, citation 1, text. */
export const splitCitations = (answer: string): Piece[] =>
  answer
    .split(/(\[\d+\])/)
    .filter((part) => part !== "")
    .map((part) => {
      const match = /^\[(\d+)\]$/.exec(part);
      return match ? { citation: Number(match[1]) } : { text: part };
    });
