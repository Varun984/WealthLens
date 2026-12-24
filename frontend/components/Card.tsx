import type { ReactNode } from "react";
import type { Source } from "@/lib/api";
import { formatDate } from "@/lib/format";

type Props = {
  title: string;
  subtitle?: string;
  sources?: Source[];
  warnings?: string[];
  children: ReactNode;
};

/** Every card shows where its numbers came from and what to be careful about. */
export function Card({ title, subtitle, sources, warnings, children }: Props) {
  return (
    <section className="flex min-w-0 flex-col gap-5 rounded border border-line bg-surface p-5 sm:p-6">
      <header>
        <h2 className="text-xl font-semibold">{title}</h2>
        {subtitle && <p className="mt-1 max-w-[75ch] text-sm text-muted">{subtitle}</p>}
      </header>
      {children}
      {warnings && warnings.length > 0 && (
        <ul className="list-disc space-y-1 pl-4 text-xs text-muted">
          {warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}
      {sources && (
        <details className="mt-auto text-xs text-muted">
          <summary className="cursor-pointer">Sources</summary>
          <ul className="mt-2 space-y-1">
            {sources.map((s) => (
              <li key={s.id} className="break-words">
                {s.id}: <code>{s.ref}</code>, as of {formatDate(s.as_of)}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
