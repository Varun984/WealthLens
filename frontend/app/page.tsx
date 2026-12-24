"use client";

import { useCallback, useEffect, useState } from "react";
import { Card } from "@/components/Card";
import { ChatSection } from "@/components/ChatSection";
import { CostSection } from "@/components/CostSection";
import { OptimiserSection } from "@/components/OptimiserSection";
import { RebalanceSection } from "@/components/RebalanceSection";
import { ReliabilitySection } from "@/components/ReliabilitySection";
import { ReviewSection } from "@/components/ReviewSection";
import { RiskSection } from "@/components/RiskSection";
import { SignalsSection } from "@/components/SignalsSection";
import { TeamScore } from "@/components/TeamScore";
import { SiteHeader } from "@/components/SiteHeader";
import { UploadForm } from "@/components/UploadForm";
import { WatchSection } from "@/components/WatchSection";
import {
  ApiError,
  DEMO_ONLY,
  loadDashboard,
  loadDemo,
  loadEvaluation,
  loadOptimiser,
  loadQuestionnaire,
  loadSignals,
  loadTeamScore,
  loadWatchYear,
  type Dashboard,
  type Evaluation,
  type OptimiseReport,
  type Questionnaire,
  type SignalsReport,
  type TeamComparison,
  type ToolResult,
  type WatchYear,
} from "@/lib/api";

const NOT_FOUND = 404;
const SLOW_MS = 5000;

export default function Home() {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [signals, setSignals] = useState<ToolResult<SignalsReport> | null>(null);
  const [optimiser, setOptimiser] = useState<ToolResult<OptimiseReport> | null>(null);
  const [questionnaire, setQuestionnaire] = useState<Questionnaire | null>(null);
  const [evaluation, setEvaluation] = useState<ToolResult<Evaluation> | null>(null);
  const [year, setYear] = useState<ToolResult<WatchYear> | null>(null);
  const [teamScore, setTeamScore] = useState<ToolResult<TeamComparison> | null>(null);
  const [loading, setLoading] = useState(true);
  const [problem, setProblem] = useState<string | null>(null);
  const [slow, setSlow] = useState(false);

  const refresh = useCallback(() => {
    const load = DEMO_ONLY
      ? loadDashboard().catch((e: ApiError) => {
          // The public copy has one family, so it loads by itself on the first visit.
          if (e.status !== NOT_FOUND) throw e;
          return loadDemo().then(loadDashboard);
        })
      : loadDashboard();
    return load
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
    if (!loading) return;
    const timer = setTimeout(() => setSlow(true), SLOW_MS);
    return () => clearTimeout(timer);
  }, [loading]);

  async function prepare() {
    if (dashboard) return;
    await loadDemo();
    await refresh();
  }

  useEffect(() => {
    void refresh();
    loadSignals()
      .then(setSignals)
      .catch((e: ApiError) => setProblem(e.message));
    loadEvaluation()
      .then(setEvaluation)
      .catch(() => {}); // the score is extra; the dashboard works without it
    loadWatchYear()
      .then(setYear)
      .catch(() => {});
    loadTeamScore()
      .then(setTeamScore)
      .catch(() => {});
    loadQuestionnaire()
      .then(setQuestionnaire)
      .catch((e: ApiError) => setProblem(e.message));
  }, [refresh]);

  return (
    <>
      <div id="agents" className="on-cover">
        <SiteHeader />
        <ReviewSection prepare={prepare} loading={loading} />
      </div>
      <main className="mx-auto w-full max-w-7xl space-y-14 px-4 py-12 sm:px-8">
        {problem && (
          <p role="alert" className="rounded border border-line bg-surface p-4">
            {problem}
          </p>
        )}
        {loading && slow && (
          <p role="status">
            The free server sleeps when nobody is visiting and is waking up. This can take a minute
            or two.
          </p>
        )}
        {!DEMO_ONLY && (
          <Card title="Load a family's statements">
            <UploadForm onLoaded={() => void refresh()} />
          </Card>
        )}
        {dashboard && (
          <div id="audit">
            <CostSection result={dashboard.costs} />
          </div>
        )}
        {year && (
          <div id="watcher">
            <WatchSection result={year} />
          </div>
        )}
        {(teamScore || evaluation) && (
          <div id="measured" className="grid items-start gap-6">
            {teamScore && <TeamScore result={teamScore} />}
            {evaluation && <ReliabilitySection result={evaluation} />}
          </div>
        )}
        {dashboard && (
          <div id="chat">
            <ChatSection />
          </div>
        )}
        <section id="models" className="space-y-6">
          <header>
            <h2 className="text-3xl font-semibold">Risk, rebalance and signals</h2>
            <p className="mt-1 text-muted">The models the agents call, open to inspection.</p>
          </header>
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
        </section>
      </main>
    </>
  );
}
