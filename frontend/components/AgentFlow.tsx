import type { Run, Specialist } from "@/lib/api";
import { flowAt, SPECIALISTS, type Flow } from "@/lib/review";

type Look = "waiting" | "working" | "done" | "sent_back" | "asked" | "not_needed";
type Thread = "idle" | "moving" | "done" | "back";

const NAMES = Object.keys(SPECIALISTS) as Specialist[];

const LOOKS: Record<Look, string> = {
  waiting: "border-current/30 text-current/75",
  not_needed: "border-current/15 text-current/50",
  working: "border-transparent bg-(--slip) text-(--slip-ink)",
  done: "border-current/60",
  sent_back: "border-turmeric bg-turmeric text-[#1b2140]",
  asked: "asking border-turmeric bg-turmeric text-[#1b2140]",
};

function Node({ title, note, look }: { title: string; note: string; look: Look }) {
  return (
    <li
      className={`flex min-h-14 list-none flex-col justify-center rounded border px-3 py-1.5 leading-tight transition-colors duration-300 ${LOOKS[look]}`}
    >
      <span className="font-semibold">{title}</span>
      <span className="text-sm">{note}</span>
    </li>
  );
}

/** Stitches between two columns, fanning out on the side that has several agents. */
function Threads({ states, wide }: { states: Thread[]; wide: "left" | "right" }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 100 100"
      preserveAspectRatio="none"
      className="hidden h-full w-full lg:block"
    >
      {states.map((state, i) => {
        const y = ((i + 0.5) / states.length) * 100;
        const [from, to] = wide === "right" ? [50, y] : [y, 50];
        return (
          <path
            key={i}
            d={`M4 ${from} C50 ${from} 50 ${to} 96 ${to}`}
            className={`stitch ${state === "idle" ? "" : `stitch-${state}`}`}
          />
        );
      })}
    </svg>
  );
}

const SPECIALIST_NOTES: Record<Flow["specialists"][Specialist], [Look, string]> = {
  waiting: ["waiting", "Waiting"],
  working: ["working", "Working"],
  reported: ["done", "Handed in"],
  sent_back: ["sent_back", "Sent back to redo"],
  accepted: ["done", "Accepted"],
  not_needed: ["not_needed", "Not needed"],
};
const STAGE_NOTES = {
  planner: { waiting: "Splits the goal into tasks", working: "Planning", done: "Plan ready" },
  reviewer: { waiting: "Checks every finding", working: "Checking", done: "Satisfied" },
  writer: { waiting: "Writes one report", working: "Writing", done: "Report ready" },
};
const PERSON_NOTES: Record<Flow["person"], [Look, string]> = {
  waiting: ["waiting", "Nothing happens without you"],
  asked: ["asked", "Your approval is needed"],
  decided: ["done", "Decided"],
  not_needed: ["done", "Nothing to approve"],
};

const toSpecialist = (s: Flow["specialists"][Specialist]): Thread =>
  s === "working" ? "moving" : s === "waiting" || s === "not_needed" ? "idle" : "done";
const next = (from: string, to: string): Thread =>
  to === "working" || to === "asked" ? "moving" : from === "done" && to !== "waiting" ? "done" : "idle";

type Props = { run: Run | null; step: number };

/** The team as a picture: who has the work now, and where it goes next. */
export function AgentFlow({ run, step }: Props) {
  const flow = flowAt(run, step);
  const toReviewer = (s: Flow["specialists"][Specialist]): Thread => {
    if (s === "sent_back") return "back";
    if (s === "accepted") return "done";
    return s === "reported" ? (flow.reviewer === "working" ? "moving" : "done") : "idle";
  };
  const stage = (name: "planner" | "reviewer" | "writer", title: string) => {
    const state = flow[name];
    return (
      <Node
        title={title}
        note={state === "sent_back" ? "Sent work back" : STAGE_NOTES[name][state]}
        look={state}
      />
    );
  };
  const [personLook, personNote] = PERSON_NOTES[flow.person];
  return (
    <ul
      aria-label="The agents and what each is doing"
      className="grid items-center gap-2 lg:grid-cols-[9.5rem_minmax(2rem,1fr)_14.5rem_minmax(2rem,1fr)_9.5rem_minmax(1.5rem,0.6fr)_8.5rem_minmax(1.5rem,0.6fr)_11rem] lg:gap-0"
    >
      {stage("planner", "Planner")}
      <Threads wide="right" states={NAMES.map((n) => toSpecialist(flow.specialists[n]))} />
      <li className="list-none">
        <ul className="grid grid-cols-2 gap-2 lg:grid-cols-1">
          {NAMES.map((n) => {
            const [look, note] = SPECIALIST_NOTES[flow.specialists[n]];
            return <Node key={n} title={SPECIALISTS[n]} note={note} look={look} />;
          })}
        </ul>
      </li>
      <Threads wide="left" states={NAMES.map((n) => toReviewer(flow.specialists[n]))} />
      {stage("reviewer", "Reviewer")}
      <Threads wide="left" states={[next(flow.reviewer, flow.writer)]} />
      {stage("writer", "Writer")}
      <Threads wide="left" states={[next(flow.writer, flow.person)]} />
      <Node title="You" note={personNote} look={personLook} />
    </ul>
  );
}
