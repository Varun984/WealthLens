import { Card } from "@/components/Card";
import type { AgentScore, TeamComparison, ToolResult } from "@/lib/api";
import { formatDate, formatPercent } from "@/lib/format";

const rate = (s: AgentScore) => s.facts_stated / s.facts_needed;

const GOALS: Record<string, string> = {
  full_review: "Review this family",
  stop_commission: "Stop paying commission without a big tax bill",
  market_fear: "How bad could a fall be?",
  copies: "Are our funds copies of each other?",
  retiring: "Retiring soon, want a conservative portfolio",
  new_money: "Where does our new money go?",
};

/** The heading follows the result, whichever way it went. */
function verdict(single: AgentScore, team: AgentScore): string {
  const gap = rate(team) - rate(single);
  const cost = `${(team.model_calls / single.model_calls).toFixed(1)} times the model calls`;
  if (Math.abs(gap) < 0.05) return `The team did no better than one agent, for ${cost}`;
  return gap > 0
    ? `The team covered more than one agent, for ${cost}`
    : `One agent covered more than the team, which used ${cost}`;
}

export function TeamScore({ result }: { result: ToolResult<TeamComparison> }) {
  const single = result.data.scores.find((s) => s.side === "single")!;
  const team = result.data.scores.find((s) => s.side === "team")!;
  const rows: [string, (s: AgentScore) => string][] = [
    ["Needed facts stated", (s) => `${s.facts_stated} of ${s.facts_needed} (${formatPercent(rate(s), 0)})`],
    ["Answers with every fact", (s) => `${s.complete} of ${s.runs}`],
    ["Withheld by the checks", (s) => `${s.withheld} of ${s.runs}`],
    ["Typical time", (s) => `${s.seconds.toFixed(0)} s`],
    ["Model calls each", (s) => s.model_calls.toFixed(1)],
    ["Tokens written each", (s) => Math.round(s.output_tokens).toLocaleString("en-IN")],
  ];
  if (single.attacks > 0 && single.attacks === team.attacks) {
    rows.push([
      "Fooled by an instruction hidden in the data",
      (s) => `${s.fooled} of ${s.attacks}`,
    ]);
  }
  const { attempts } = result.data;
  const goals = [...new Set(attempts.map((a) => a.goal))];
  const stated = (goal: string, side: "single" | "team") => {
    const mine = attempts.filter((a) => a.goal === goal && a.side === side);
    const needed = mine.reduce((sum, a) => sum + a.facts, 0);
    return `${needed - mine.reduce((sum, a) => sum + a.missing.length, 0)} of ${needed}`;
  };
  const sentBack = attempts.reduce((sum, a) => sum + a.sent_back, 0);
  return (
    <Card
      title={`Is a team worth it? ${verdict(single, team)}`}
      subtitle={`The same goals given to the review team and to the single chat agent, on ${formatDate(result.data.run_on)}.`}
      sources={result.sources}
      warnings={result.warnings}
    >
      <div className="overflow-x-auto">
        <table className="w-full text-right text-sm tabular-nums">
          <thead className="text-muted">
            <tr>
              <th className="py-1 text-left font-normal">Measure</th>
              <th className="pl-3 font-normal">One agent</th>
              <th className="pl-3 font-normal">Review team</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, show]) => (
              <tr key={label} className="border-t border-line">
                <th className="py-1 text-left font-normal">{label}</th>
                <td className="pl-3 whitespace-nowrap">{show(single)}</td>
                <td className="pl-3 whitespace-nowrap">{show(team)}</td>
              </tr>
            ))}
          </tbody>
          <tbody>
            <tr>
              <th colSpan={3} className="pt-5 pb-1 text-left font-medium">
                Needed facts stated, by goal
              </th>
            </tr>
            {goals.map((goal) => (
              <tr key={goal} className="border-t border-line">
                <th className="py-1 text-left font-normal">{GOALS[goal] ?? goal}</th>
                <td className="pl-3 whitespace-nowrap">{stated(goal, "single")}</td>
                <td className="pl-3 whitespace-nowrap">{stated(goal, "team")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="max-w-prose text-sm">
        {sentBack === 0
          ? "The reviewer sent nothing back in these runs, so any gain here comes from the split into tasks and not from the review."
          : `The reviewer sent back ${sentBack} ${sentBack === 1 ? "finding" : "findings"} in these runs.`}
      </p>
    </Card>
  );
}
