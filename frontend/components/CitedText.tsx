"use client";

import { useState } from "react";
import type { ToolCall } from "@/lib/api";
import { splitCitations } from "@/lib/citations";

/** Text whose citations open the tool result behind them. */
export function CitedText({ text, calls }: { text: string; calls: ToolCall[] }) {
  const [open, setOpen] = useState<ToolCall | null>(null);
  return (
    <>
      <p className="max-w-prose whitespace-pre-line">
        {splitCitations(text).map((piece, i) => {
          if ("text" in piece) return piece.text;
          const call = calls.find((c) => c.citation === piece.citation);
          return (
            <button
              key={i}
              onClick={() => setOpen(open === call ? null : (call ?? null))}
              aria-label={`Show source ${piece.citation}`}
              className="mx-0.5 rounded border border-line px-1 text-xs"
            >
              {piece.citation}
            </button>
          );
        })}
      </p>
      {open && (
        <div className="rounded-md border border-line p-3 text-xs">
          <p className="font-medium">
            {open.citation}. {open.name}
          </p>
          <p className="text-muted">
            From {open.result.sources.map((s) => `${s.ref} (${s.as_of})`).join(", ")}
          </p>
          <pre className="mt-2 max-h-72 overflow-auto">{JSON.stringify(open.result.data, null, 2)}</pre>
        </div>
      )}
    </>
  );
}
