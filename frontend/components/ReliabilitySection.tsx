import { Card } from "@/components/Card";
import type { Evaluation, ToolResult } from "@/lib/api";
import { formatDate, formatPercent } from "@/lib/format";

const OUTCOMES: Record<string, string> = {
  correct: "Correct",
  wrong: "Wrong",
  withheld: "Withheld",
  unavailable: "Not served",
};

export function ReliabilitySection({ result }: { result: ToolResult<Evaluation> }) {
  const e = result.data;
  return (
    <Card
      title={`Chat reliability: ${e.correct} of ${e.runs} answers correct (${formatPercent(e.correct / e.runs, 0)})`}
      subtitle={`Measured on ${formatDate(e.run_on)} with ${e.cases.length} fixed questions. ${e.wrong} wrong and shown, ${e.withheld} withheld by the checks. Half of the answers took under ${e.median_seconds} seconds.`}
      sources={result.sources}
      warnings={result.warnings}
    >
      <details className="text-sm">
        <summary className="cursor-pointer">Every question and result</summary>
        <ul className="mt-2 space-y-2">
          {e.cases.map((c) => (
            <li key={c.id} className="flex flex-wrap justify-between gap-x-4 border-t border-line pt-2">
              <span>{c.question}</span>
              <span className="text-muted">{c.outcomes.map((o) => OUTCOMES[o] ?? o).join(", ")}</span>
            </li>
          ))}
        </ul>
      </details>
    </Card>
  );
}
