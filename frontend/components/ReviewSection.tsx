"use client";

import { useEffect, useState, type FormEvent } from "react";
import { AgentFlow } from "@/components/AgentFlow";
import { OrderTable, RunBoard } from "@/components/RunBoard";
import { StepControl, useSteps } from "@/components/Steps";
import {
  decideReview,
  loadLatestReview,
  loadReview,
  resumeReview,
  startRecordedReview,
  startReview,
  type Profile,
  type Run,
  type RunView,
} from "@/lib/api";
import { datesInText, formatDate } from "@/lib/format";

const POLL_MS = 1500;
const PROFILES: Profile[] = ["conservative", "moderate", "aggressive"];
const HORIZONS = [1, 3, 5, 10, 15];
const GOAL =
  "Review this family. Are we paying too much, are we taking too much risk, and what should change?";
const FIELD = "rounded border border-line bg-surface px-2 py-2 text-ink";
const BUTTON = "rounded bg-accent px-4 py-2 text-on-accent disabled:opacity-50";
const QUIET_BUTTON = "rounded border border-current/40 px-4 py-2 disabled:opacity-50";
const MAIN_BUTTON =
  "rounded bg-turmeric px-5 py-2.5 font-semibold text-[#1b2140] disabled:opacity-60";

type Props = {
  /** Nothing can be reviewed until a family is loaded. */
  prepare: () => Promise<void>;
  loading: boolean;
};

/** The first thing a visitor sees: the team, what it is doing, and what it found. */
export function ReviewSection({ prepare, loading }: Props) {
  const [view, setView] = useState<RunView | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    loadLatestReview()
      .then(setView)
      .catch(() => {}); // no review yet
  }, []);

  const steps = useSteps(view?.run ?? null, view?.active ?? false);

  const id = view?.active ? view.run.id : null;
  useEffect(() => {
    if (!id) return;
    const timer = setInterval(() => {
      loadReview(id)
        .then(setView)
        .catch((e: Error) => setProblem(e.message));
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [id]);

  async function act(work: () => Promise<RunView>) {
    setBusy(true);
    setProblem(null);
    try {
      setView(await work());
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function start(work: () => Promise<RunView>) {
    void act(async () => {
      await prepare();
      const started = await work();
      steps.play();
      return started;
    });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    start(() =>
      startReview({
        goal: String(form.get("goal")),
        profile: form.get("profile") as Profile,
        years: Number(form.get("years")),
      }),
    );
  }

  const working = busy || loading || Boolean(view?.active);
  const run = view?.run ?? null;
  return (
    <>
      <div className="mx-auto w-full max-w-7xl space-y-8 px-4 pb-10 sm:px-8">
        <div className="grid items-end gap-x-12 gap-y-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
          <h1 className="text-4xl font-semibold sm:text-5xl">
            AI agents audit a family&apos;s investments, then wait for your yes
          </h1>
          <div className="space-y-5">
            <p className="max-w-[62ch] text-lg">
              A planner splits the goal into tasks. Specialists work them out with tested tools. A
              reviewer checks the findings and can send them back. Nothing happens until you approve.
            </p>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
            <button
              type="button"
              disabled={working}
              onClick={() => start(startRecordedReview)}
              className={MAIN_BUTTON}
            >
              {loading ? "Loading the family…" : view?.active ? "Working…" : "Play the recorded review"}
            </button>
            <p className="max-w-[34ch] text-sm">
              The model&apos;s replies were recorded. The tools, the arithmetic and the checks run now.
            </p>
          </div>
          </div>
        </div>
        <AgentFlow run={run} step={steps.step} />
        {run && (
          <StepControl run={run} steps={steps} active={view?.active && steps.step >= steps.last} />
        )}
        <details>
          <summary className="cursor-pointer">Give the team your own goal</summary>
          <form onSubmit={submit} className="mt-4 max-w-3xl space-y-3 text-sm">
            <label className="block space-y-1">
              <span className="block">Goal</span>
              <textarea
                name="goal"
                defaultValue={GOAL}
                required
                minLength={5}
                maxLength={400}
                rows={2}
                className={`${FIELD} w-full`}
              />
            </label>
            <div className="flex flex-wrap items-end gap-3">
              <label className="space-y-1">
                <span className="block">Risk profile</span>
                <select name="profile" defaultValue="moderate" className={FIELD}>
                  {PROFILES.map((p) => (
                    <option key={p}>{p}</option>
                  ))}
                </select>
              </label>
              <label className="space-y-1">
                <span className="block">Money stays invested for</span>
                <select name="years" defaultValue={10} className={FIELD}>
                  {HORIZONS.map((y) => (
                    <option key={y} value={y}>
                      {y === 1 ? "1 year" : `${y} years`}
                    </option>
                  ))}
                </select>
              </label>
              <button disabled={working} className={QUIET_BUTTON}>
                Start a review
              </button>
            </div>
          </form>
        </details>
        {problem && (
          <p role="alert" className="rounded bg-thread px-4 py-3 text-[#741a2f]">
            {problem}
          </p>
        )}
      </div>
      {view && (
        <div className="bg-surface text-ink">
          <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-8 sm:px-8">
            <Status
              view={view}
              busy={busy}
              onResume={() =>
                void act(async () => {
                  const resumed = await resumeReview(view.run.id);
                  steps.play();
                  return resumed;
                })
              }
            />
            <RunBoard run={view.run} step={steps.step} live={view.active || steps.moving}>
              {view.run.proposals.length > 0 && (
                <Approval
                  key={view.run.id}
                  run={view.run}
                  busy={busy}
                  onDecide={(ids) =>
                    void act(async () => {
                      const decided = await decideReview(view.run.id, ids);
                      steps.showAll();
                      return decided;
                    })
                  }
                />
              )}
            </RunBoard>
          </div>
        </div>
      )}
    </>
  );
}

function Status({ view, busy, onResume }: { view: RunView; busy: boolean; onResume: () => void }) {
  const { run, active } = view;
  const cutOff = run.status === "paused" || (run.status === "running" && !active);
  return (
    <div className="space-y-2 text-sm" aria-live="polite">
      <h2 className="max-w-[60ch] text-xl font-semibold">{run.request.goal}</h2>
      <p className="text-muted">
        <span className="capitalize">{run.request.profile}</span> profile, {run.request.years} {run.request.years === 1 ? "year" : "years"}.
        {run.recorded_on &&
          ` Recorded: the model's replies are from ${formatDate(run.recorded_on)}. The tools and checks run now.`}
      </p>
      {active && <p>Working. You can leave this page; progress is saved after every step.</p>}
      {cutOff && (
        <div className="flex flex-wrap items-center gap-3">
          <p>
            Stopped before the end.{" "}
            {run.paused_because ?? "It was cut off, for example by a restart"}. Finished tasks are
            saved.
          </p>
          <button disabled={busy} onClick={onResume} className={QUIET_BUTTON}>
            Resume
          </button>
        </div>
      )}
    </div>
  );
}

type ApprovalProps = { run: Run; busy: boolean; onDecide: (approved: number[]) => void };

function Approval({ run, busy, onDecide }: ApprovalProps) {
  const [chosen, setChosen] = useState<number[]>([]);
  const { decision } = run;
  const toggle = (id: number) =>
    setChosen((all) => (all.includes(id) ? all.filter((x) => x !== id) : [...all, id]));
  return (
    <div className="space-y-4 rounded border-2 border-turmeric p-4 text-sm">
      <div>
        <h3 className="text-base font-semibold">
          {decision ? "Your decision" : "Your approval is needed"}
        </h3>
        <p className="text-muted">
          {decision
            ? `Recorded as audit log entry ${decision.audit_id}. All orders are simulated; nothing was sent anywhere.`
            : "No order exists until you approve it. Even then, all orders are simulated and nothing is sent anywhere."}
        </p>
      </div>
      {run.proposals.map((p) => {
        const approved = decision?.approved.includes(p.audit_id);
        return (
          <div key={p.audit_id} className="space-y-2">
            {decision ? (
              <p className="font-medium">
                {approved ? "✓ Approved" : "✕ Declined"}: {p.title}
              </p>
            ) : (
              <label className="flex items-start gap-2 font-medium">
                <input
                  type="checkbox"
                  checked={chosen.includes(p.audit_id)}
                  onChange={() => toggle(p.audit_id)}
                  className="mt-1"
                />
                {p.title}
              </label>
            )}
            <p className="text-muted">
              {datesInText(p.detail)}. Audit log entry {p.audit_id}.
            </p>
            {approved !== false && <OrderTable orders={p.orders} />}
          </div>
        );
      })}
      {!decision && (
        <div className="flex flex-wrap gap-3">
          <button
            disabled={busy || chosen.length === 0}
            onClick={() => onDecide(chosen)}
            className={BUTTON}
          >
            Approve selected
          </button>
          <button disabled={busy} onClick={() => onDecide([])} className={QUIET_BUTTON}>
            Decline all
          </button>
        </div>
      )}
    </div>
  );
}
