"use client";

import { useEffect, useMemo, useState } from "react";
import { SECTIONS, TERMINAL_EVENTS } from "@/lib/constants";
import { questionRefs } from "@/lib/format";
import type { Counters, JobEvent, SectionId, Slot } from "@/lib/types";

export type QuestionState = "pending" | "writing" | "done" | "flagged";

export interface RunState {
  events: JobEvent[];
  stage: string;
  stageStart: Record<string, number>;
  cost: number;
  counters: Counters | null;
  progress: Partial<Record<SectionId, { done: number; total: number }>>;
  render: { done: number; total: number; file: string };
  start: number;
  end: number;
  pausedTotal: number;
  pausedAt: number;
  slots: Map<number, Slot>;
  /** Per question number: where it is in the pipeline. */
  questions: Map<number, QuestionState>;
  /** Per question number: warnings logged about it (critic rejections, solver disagreements…). */
  troubles: Map<number, number>;
  terminal: JobEvent | null;
  connected: boolean;
}

/** Question numbers that belong to a section, from the plan if we have it, else from the fixed pattern. */
export function sectionNumbers(section: SectionId, slots?: Map<number, Slot>): number[] {
  if (slots && slots.size) {
    return [...slots.values()].filter((s) => s.section === section).map((s) => s.number).sort((a, b) => a - b);
  }
  const s = SECTIONS.find((x) => x.id === section)!;
  const out: number[] = [];
  for (const [a, b] of [s.main, s.bonus].filter(Boolean) as [number, number][]) for (let n = a; n <= b; n++) out.push(n);
  return out;
}

export function reduceEvents(events: JobEvent[]): Omit<RunState, "events" | "connected"> {
  const progress: RunState["progress"] = {};
  const stageStart: Record<string, number> = {};
  const slots = new Map<number, Slot>();
  const accepted = new Map<SectionId, number[]>();
  const flagged = new Map<SectionId, number[]>();
  const touched = new Set<number>();
  const troubles = new Map<number, number>();
  let stage = "";
  let cost = 0;
  let counters: Counters | null = null;
  let render = { done: 0, total: 6, file: "" };
  let start = 0;
  let end = 0;
  let pausedTotal = 0;
  let pausedAt = 0;
  let terminal: JobEvent | null = null;

  for (const e of events) {
    if (e.ts && !start) start = e.ts;
    if (e.ts) end = e.ts;
    if (e.cost !== undefined) cost = e.cost;
    switch (e.type) {
      case "plan":
        // A plan starts the run, or a resume of it: question states start again from what it reports next.
        accepted.clear();
        flagged.clear();
        touched.clear();
        troubles.clear();
        for (const s of e.slots ?? []) slots.set(s.number, s);
        break;
      case "progress":
        if (!e.section) break;
        progress[e.section] = { done: e.done ?? 0, total: (e as { total?: number }).total ?? 0 };
        if (e.numbers) accepted.set(e.section, e.numbers);
        else accepted.set(e.section, sectionNumbers(e.section, slots).slice(0, e.done ?? 0)); // runs before the ledger existed
        flagged.set(e.section, e.flagged_numbers ?? []);
        break;
      case "stage":
        if (e.stage) {
          stage = e.stage;
          if (e.ts) stageStart[e.stage] = e.ts;
        }
        break;
      case "log": {
        const refs = questionRefs(e.message);
        for (const n of refs) touched.add(n);
        if (e.level === "warn" || e.level === "error") for (const n of refs) troubles.set(n, (troubles.get(n) ?? 0) + 1);
        break;
      }
      case "paused":
        if (e.ts) pausedAt = e.ts;
        break;
      case "counters":
        counters = e as unknown as Counters;
        break;
      case "render":
        render = { done: e.done ?? 0, total: (e as { total?: number }).total ?? 6, file: e.file ?? "" };
        break;
    }
    if ((e.type === "resumed" || TERMINAL_EVENTS.includes(e.type)) && e.ts && pausedAt) {
      pausedTotal += e.ts - pausedAt;
      pausedAt = 0;
    }
    if (TERMINAL_EVENTS.includes(e.type)) terminal = e;
    if (e.type === "resumed") terminal = null; // a run picked up again after it stopped is live once more
    if (e.type === "done") {
      stage = "done";
      if (e.ts) stageStart.done = e.ts;
    }
  }

  const questions = new Map<number, QuestionState>();
  const acceptedSet = new Set([...accepted.values()].flat());
  const flaggedSet = new Set([...flagged.values()].flat());
  // A question mentioned in the log but not yet accepted is being drafted, checked or rewritten.
  for (const n of touched) questions.set(n, "writing");
  for (const n of acceptedSet) questions.set(n, flaggedSet.has(n) ? "flagged" : "done");

  return { stage, stageStart, cost, counters, progress, render, start, end, pausedTotal, pausedAt, slots, questions, troubles, terminal };
}

/** Streams a job's events over SSE; the server replays everything since the job started. */
const NO_EVENTS: JobEvent[] = [];

export function useJobEvents(jobId: string | null, epoch = 0): RunState {
  // Events are kept with the id they belong to, so switching runs never shows the previous run's log.
  const [stream, setStream] = useState<{ id: string | null; events: JobEvent[] }>({ id: null, events: NO_EVENTS });
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!jobId) return;
    const es = new EventSource(`/api/jobs/${jobId}/events`);
    let buffer: JobEvent[] = [];
    let raf = 0;
    // A replay delivers hundreds of events at once: batch them per frame.
    const flush = () => {
      raf = 0;
      const batch = buffer;
      buffer = [];
      setStream((prev) => (prev.id === jobId ? { id: jobId, events: prev.events.concat(batch) } : { id: jobId, events: batch }));
    };
    es.onopen = () => setConnected(true);
    es.onmessage = (m) => {
      const ev: JobEvent = JSON.parse(m.data);
      buffer.push(ev);
      if (!raf) raf = requestAnimationFrame(flush);
      if (TERMINAL_EVENTS.includes(ev.type)) es.close();
    };
    es.onerror = () => {
      setConnected(false);
      es.close();
    };
    return () => {
      es.close();
      if (raf) cancelAnimationFrame(raf);
      setConnected(false);
      // A remount (e.g. React strict mode) replays from the start; drop what we had.
      setStream({ id: null, events: NO_EVENTS });
    };
    // epoch changes when a stopped run is resumed: the old stream has ended, so replay from the start.
  }, [jobId, epoch]);

  const events = stream.id === jobId ? stream.events : NO_EVENTS;
  const derived = useMemo(() => reduceEvents(events), [events]);
  return { events, connected, ...derived };
}

/** Ticks once a second while `on`, for elapsed timers. */
export function useNow(on: boolean) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(t);
  }, [on]);
  return now;
}
