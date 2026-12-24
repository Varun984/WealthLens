import { formatPercent } from "@/lib/format";

/** Horizontal bars with every value printed, so nothing depends on reading a bar's length. */
export function BarList({ items }: { items: { label: string; value: number }[] }) {
  const largest = Math.max(...items.map((i) => i.value));
  return (
    <ul className="space-y-2 text-sm">
      {items.map(({ label, value }) => (
        <li key={label}>
          <div className="flex justify-between gap-4">
            <span>{label}</span>
            <span className="tabular-nums">{formatPercent(value)}</span>
          </div>
          <div
            className="mt-1 h-2 rounded-r bg-series-1"
            style={{ width: `${(value / largest) * 100}%` }}
          />
        </li>
      ))}
    </ul>
  );
}
