"use client";

import { useCallback, useEffect, useState } from "react";
import { Card } from "@/components/Card";
import { ChatSection } from "@/components/ChatSection";
import { CostSection } from "@/components/CostSection";
import { OptimiserSection } from "@/components/OptimiserSection";
import { RebalanceSection } from "@/components/RebalanceSection";
import { ReliabilitySection } from "@/components/ReliabilitySection";
import { RiskSection } from "@/components/RiskSection";
import { SignalsSection } from "@/components/SignalsSection";
import { UploadForm } from "@/components/UploadForm";
import {
  ApiError,
  loadDashboard,
  loadEvaluation,
  loadOptimiser,
  loadQuestionnaire,
  loadSignals,
  type Dashboard,
  type Evaluation,
  type OptimiseReport,
  type Questionnaire,
  type SignalsReport,
  type ToolResult,
} from "@/lib/api";

const NOT_FOUND = 404;

export default function Home() {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [signals, setSignals] = useState<ToolResult<SignalsReport> | null>(null);
  const [optimiser, setOptimiser] = useState<ToolResult<OptimiseReport> | null>(null);
  const [questionnaire, setQuestionnaire] = useState<Questionnaire | null>(null);
  const [evaluation, setEvaluation] = useState<ToolResult<Evaluation> | null>(null);
  const [loading, setLoading] = useState(true);
  const [problem, setProblem] = useState<string | null>(null);

  const refresh = useCallback(() => {
    loadDashboard()
      .then((d) => {
        setDashboard(d);
        setProblem(null);
        setLoading(false);
        return loadOptimiser().then(setOptimiser);
      })
      .catch((e: ApiError) => {
        // Nothing uploaded yet is the normal first visit, not a problem.
        setLoading(false);
        if (e.status !== NOT_FOUND) setProblem(e.message);
      });
  }, []);

  useEffect(() => {
    refresh();
    loadSignals()
      .then(setSignals)
      .catch((e: ApiError) => setProblem(e.message));
    loadEvaluation()
      .then(setEvaluation)
      .catch(() => {}); // the score is extra; the dashboard works without it
    loadQuestionnaire()
      .then(setQuestionnaire)
      .catch((e: ApiError) => setProblem(e.message));
  }, [refresh]);

  return (
    <main className="mx-auto w-full max-w-7xl space-y-4 p-4 sm:p-8">
      <header>
        <h1 className="text-3xl font-semibold">WealthLens</h1>
        <p className="text-sm text-muted">
          An audit of what a family&apos;s investments cost, with a source for every number.
        </p>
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
      {loading && <p className="text-sm text-muted">Looking for a loaded portfolio…</p>}
      {dashboard && <CostSection result={dashboard.costs} />}
      {dashboard && <ChatSection />}
      {evaluation && <ReliabilitySection result={evaluation} />}
      {dashboard && <RiskSection dashboard={dashboard} />}
      {dashboard && !optimiser && !problem && (
        <p className="text-sm text-muted">Running the optimiser backtests…</p>
      )}
      {optimiser && <OptimiserSection result={optimiser} />}
      {optimiser && questionnaire && <RebalanceSection questionnaire={questionnaire} />}
      {signals ? (
        <SignalsSection result={signals} />
      ) : (
        !problem && <p className="text-sm text-muted">Running the signal backtests…</p>
      )}
    </main>
  );
}
