const LINKS = [
  ["#audit", "Audit"],
  ["#watcher", "Watcher"],
  ["#measured", "Measured"],
  ["#chat", "Chat"],
  ["#models", "Models"],
];

export function SiteHeader() {
  return (
    <header className="mx-auto flex w-full max-w-7xl flex-wrap items-baseline justify-between gap-x-8 gap-y-2 px-4 pt-5 pb-10 sm:px-8 sm:pb-14">
      <div className="flex flex-wrap items-baseline gap-x-5">
        <span className="text-xl font-bold">WealthLens</span>
        <span className="text-sm">
          Research demo with synthetic data. Not investment advice. No real orders are placed.
        </span>
      </div>
      <nav aria-label="Sections">
        <ul className="flex flex-wrap gap-x-5">
          {LINKS.map(([href, name]) => (
            <li key={href}>
              <a href={href} className="underline-offset-4 hover:underline">
                {name}
              </a>
            </li>
          ))}
        </ul>
      </nav>
    </header>
  );
}
