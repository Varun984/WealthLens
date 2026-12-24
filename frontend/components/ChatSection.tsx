"use client";

import { useState, type FormEvent } from "react";
import { Card } from "@/components/Card";
import { CitedText } from "@/components/CitedText";
import { askQuestion, type Answer, type Turn } from "@/lib/api";

type Exchange = { question: string; answer: Answer };

const EXAMPLES = [
  "How much commission do we pay each year?",
  "Is it worth moving to direct plans if we stay invested for 10 years? Our profile is moderate.",
  "How risky is this portfolio?",
];

const STEPS = { model: "Model", tool: "Tool", check: "Check of" };

export function ChatSection() {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function ask(text: string) {
    setBusy(true);
    setProblem(null);
    // Only answers that passed the checks are sent back as context.
    const history = exchanges
      .filter((e) => e.answer.status === "answered")
      .flatMap((e): Turn[] => [
        { role: "user", text: e.question },
        { role: "assistant", text: e.answer.text },
      ]);
    try {
      const answer = await askQuestion(text, history.slice(-10));
      setExchanges((all) => [...all, { question: text, answer }]);
      setQuestion("");
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (question.trim()) void ask(question.trim());
  }

  return (
    <Card
      title="Ask about this portfolio"
      subtitle="Every number is checked against a tool result before it is shown. Select a citation to see the result. Questions go to Google's Gemini API, so use the demo family only."
    >
      <ol className="space-y-6" aria-live="polite">
        {exchanges.map((e, i) => (
          <li key={i} className="space-y-2">
            <p className="font-medium">{e.question}</p>
            <AnswerView answer={e.answer} />
          </li>
        ))}
      </ol>
      {exchanges.length === 0 && (
        <div className="flex flex-wrap gap-2">
          {EXAMPLES.map((example) => (
            <button
              key={example}
              disabled={busy}
              onClick={() => void ask(example)}
              className="rounded-2xl border border-line px-3 py-1 text-sm disabled:opacity-50"
            >
              {example}
            </button>
          ))}
        </div>
      )}
      <form onSubmit={submit} className="flex gap-2">
        <input
          aria-label="Your question"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={2000}
          className="min-w-0 flex-1 rounded-md border border-line bg-transparent px-3 py-2 text-sm"
        />
        <button
          disabled={busy || !question.trim()}
          className="rounded-md bg-accent px-4 py-2 text-sm text-on-accent disabled:opacity-50"
        >
          {busy ? "Thinking…" : "Ask"}
        </button>
      </form>
      {busy && (
        <p role="status" className="text-sm text-muted">
          Calling the tools and checking the numbers. This can take up to a minute.
        </p>
      )}
      {problem && (
        <p role="alert" className="text-sm">
          {problem}
        </p>
      )}
    </Card>
  );
}

function AnswerView({ answer }: { answer: Answer }) {
  return (
    <>
      <CitedText text={answer.text} calls={answer.calls} />
      {answer.status === "withheld" && answer.problems.length > 0 && (
        <p className="text-xs text-muted">Why: {answer.problems.join(". ")}</p>
      )}
      <details className="text-xs text-muted">
        <summary className="cursor-pointer">
          How this answer was made ({answer.trace.length} steps,{" "}
          {(answer.trace.reduce((sum, t) => sum + t.milliseconds, 0) / 1000).toFixed(1)} seconds)
        </summary>
        <ol className="mt-2 list-decimal space-y-1 pl-5">
          {answer.trace.map((t, i) => (
            <li key={i}>
              {STEPS[t.kind]} {t.name}: {t.ok ? "passed" : "failed"}, {t.milliseconds} ms
              {t.output_tokens > 0 && `, ${t.output_tokens} tokens`}
              {t.detail && `. ${t.detail}`}
            </li>
          ))}
        </ol>
      </details>
    </>
  );
}
