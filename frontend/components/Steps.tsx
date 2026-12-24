"use client";

import { useEffect, useState } from "react";
import type { Run } from "@/lib/api";
import { describe } from "@/lib/review";

const STEP_MS = 900;

export type Steps = {
  step: number;
  last: number;
  moving: boolean;
  play: () => void;
  pause: () => void;
  choose: (step: number) => void;
  showAll: () => void;
};

/** Walks through a run one step at a time, also when several steps arrive together. */
export function useSteps(run: Run | null, active: boolean): Steps {
  const [chosen, setChosen] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const last = run?.events.length ?? 0;
  const step = chosen === null ? last : Math.min(chosen, last);
  const moving = playing && (active || step < last);

  useEffect(() => {
    if (!moving) return;
    const timer = setInterval(() => {
      setChosen((n) => (n === null ? null : Math.min(n + 1, last)));
    }, STEP_MS);
    return () => clearInterval(timer);
  }, [moving, last]);

  return {
    step,
    last,
    moving,
    play: () => {
      setChosen(0);
      setPlaying(true);
    },
    pause: () => {
      setChosen(step);
      setPlaying(false);
    },
    choose: (n) => {
      setPlaying(false);
      setChosen(n);
    },
    showAll: () => {
      setPlaying(false);
      setChosen(null);
    },
  };
}

type Props = { run: Run; steps: Steps; active?: boolean };

/** What is happening now, with a way back to any earlier step. */
export function StepControl({ run, steps, active = false }: Props) {
  const { step, last, moving } = steps;
  const current = run.events[step - 1];
  return (
    <div className="space-y-2">
      <p className="min-h-6" aria-live={moving ? "polite" : "off"}>
        {current ? describe(current) : "Planner is splitting the goal into tasks"}
        {current && !current.ok && `. ${current.detail}`}
      </p>
      {!active && last > 1 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <button
            type="button"
            onClick={moving ? steps.pause : steps.play}
            className="rounded border border-current/40 px-3 py-1.5"
          >
            {moving ? "Pause" : "Play it again"}
          </button>
          <input
            type="range"
            min={0}
            max={last}
            value={step}
            onChange={(e) => steps.choose(Number(e.target.value))}
            aria-label="Step through this run"
            className="min-w-40 flex-1 accent-turmeric"
          />
          <span className="tabular-nums">
            Step {step} of {last}
          </span>
        </div>
      )}
    </div>
  );
}
