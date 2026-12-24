"use client";

import { useCallback, useEffect, useState } from "react";
import { Card } from "@/components/Card";
import { RiskSection } from "@/components/RiskSection";
import { SignalsSection } from "@/components/SignalsSection";
import { UploadForm } from "@/components/UploadForm";
import {
  ApiError,
  loadDashboard,
  loadSignals,
  type Dashboard,
  type SignalsReport,
  type ToolResult,
} from "@/lib/api";

const NOT_FOUND = 404;

export default function Home() {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [signals, setSignals] = useState<ToolResult<SignalsReport> | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const refresh = useCallback(() => {
    loadDashboard()
      .then((d) => {
        setDashboard(d);
        setProblem(null);
      })
      .catch((e: ApiError) => {
        // Nothing uploaded yet is the normal first visit, not a problem.
        if (e.status !== NOT_FOUND) setProblem(e.message);
      });
  }, []);

  useEffect(() => {
    refresh();
    loadSignals()
      .then(setSignals)
      .catch((e: ApiError) => setProblem(e.message));
  }, [refresh]);

  return (
    <main className="mx-auto w-full max-w-7xl space-y-4 p-4 sm:p-8">
      <header>
        <h1 className="text-3xl font-semibold">WealthLens</h1>
        <p className="text-sm text-muted">
          Research demo with synthetic data. Not investment advice. No real orders are placed.
        </p>
      </header>
      <Card title="Load a family's statements">
        <UploadForm onLoaded={refresh} />
      </Card>
      {problem && (
        <p role="alert" className="rounded-lg border border-line bg-surface p-4 text-sm">
          {problem}
        </p>
      )}
      {dashboard && <RiskSection dashboard={dashboard} />}
      {signals ? (
        <SignalsSection result={signals} />
      ) : (
        !problem && <p className="text-sm text-muted">Running the signal backtests…</p>
      )}
    </main>
  );
}
