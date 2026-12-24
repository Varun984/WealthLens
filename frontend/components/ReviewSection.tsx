"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Card } from "@/components/Card";
import { OrderTable, RunBoard } from "@/components/RunBoard";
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
const FIELD = "rounded-md border border-line bg-surface px-2 py-2";
const BUTTON = "rounded-md bg-ink px-4 py-2 text-surface disabled:opacity-50";
const QUIET_BUTTON = "rounded-md border border-line px-4 py-2 disabled:opacity-50";

export function ReviewSection() {
  const [view, setView] = useState<RunView | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    loadLatestReview()
      .then(setView)
      .catch(() => {}); // no review yet
  }, []);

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

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void act(() =>
      startReview({
        goal: String(form.get("goal")),
        profile: form.get("profile") as Profile,
        years: Number(form.get("years")),
      }),
    );
  }

  const working = busy || Boolean(view?.active);
  return (
    <Card
      title="Review this family"
      subtitle="Give one goal. A planner splits it into tasks, specialists work on them with tested tools, a reviewer checks their work and can send it back, and then everything stops for your approval."
    >
      <form onSubmit={submit} className="space-y-3 text-sm">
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
          <button disabled={working} className={BUTTON}>
            {view?.active ? "Working…" : "Start a review"}
          </button>
          <button
            type="button"
            disabled={working}
            onClick={() => void act(startRecordedReview)}
            className={QUIET_BUTTON}
          >
            Play the recorded review
          </button>
        </div>
      </form>
      {problem && (
        <p role="alert" className="text-sm">
          {problem}
        </p>
      )}
      {view && (
        <div className="space-y-5 border-t border-line pt-4">
          <Status view={view} busy={busy} onResume={() => void act(() => resumeReview(view.run.id))} />
          <RunBoard key={view.run.id} run={view.run} live={view.active} />
          {view.run.proposals.length > 0 && (
            <Approval
              key={`${view.run.id} approval`}
              run={view.run}
              busy={busy}
              onDecide={(ids) => void act(() => decideReview(view.run.id, ids))}
            />
          )}
        </div>
      )}
    </Card>
  );
}

function Status({ view, busy, onResume }: { view: RunView; busy: boolean; onResume: () => void }) {
  const { run, active } = view;
  const cutOff = run.status === "paused" || (run.status === "running" && !active);
  return (
    <div className="space-y-2 text-sm" aria-live="polite">
      <p className="font-medium">{run.request.goal}</p>
      <p className="text-muted">
        {run.request.profile} profile, {run.request.years} {run.request.years === 1 ? "year" : "years"}.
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
    <div className="space-y-4 rounded-md border-2 border-ink p-4 text-sm">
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
