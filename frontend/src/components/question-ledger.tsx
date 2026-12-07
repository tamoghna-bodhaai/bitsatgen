"use client";

import { useRef, useState } from "react";
import { SECTIONS } from "@/lib/constants";
import type { SectionId, Slot } from "@/lib/types";
import { cn } from "@/lib/utils";

export type CellState = "pending" | "writing" | "done" | "built" | "flagged";

export interface LedgerCell {
  number: number;
  section: SectionId;
  bonus: boolean;
  state: CellState;
  topic?: string;
  qtype?: string;
  difficulty?: string;
  answer?: string;
  troubles?: number;
}

const STATE_TEXT: Record<CellState, string> = {
  pending: "Not started",
  writing: "Being written or checked",
  done: "Accepted",
  built: "Built by code",
  flagged: "Flagged for review",
};

/** Cells for every question number, filled from whatever is known (plan, live state, finished paper). */
export function buildCells(
  get: (n: number) => Partial<LedgerCell> | undefined,
  slots?: Map<number, Slot>,
): LedgerCell[] {
  const cells: LedgerCell[] = [];
  for (const s of SECTIONS) {
    for (const [range, bonus] of [[s.main, false], [s.bonus, true]] as const) {
      if (!range) continue;
      for (let n = range[0]; n <= range[1]; n++) {
        const slot = slots?.get(n);
        cells.push({
          number: n,
          section: s.id,
          bonus,
          state: "pending",
          topic: slot?.topic,
          qtype: slot?.qtype,
          difficulty: slot?.difficulty,
          ...get(n),
        });
      }
    }
  }
  return cells;
}

/**
 * The 142 questions as squares on graph paper, one row per section. Squares fill with ink as questions
 * are accepted; the highlighter marks the ones being worked on right now.
 * One tab stop for the whole ledger; arrow keys move between questions.
 */
export function QuestionLedger({
  cells,
  live,
  show = "number",
  caption,
}: {
  cells: LedgerCell[];
  live: boolean;
  show?: "number" | "answer";
  caption?: React.ReactNode;
}) {
  const [active, setActive] = useState<number>(cells[0]?.number ?? 1);
  const refs = useRef(new Map<number, HTMLButtonElement>());
  const order = cells.map((c) => c.number);
  const current = cells.find((c) => c.number === active);

  function move(e: React.KeyboardEvent, n: number) {
    const i = order.indexOf(n);
    const next =
      e.key === "ArrowRight" ? order[i + 1]
      : e.key === "ArrowLeft" ? order[i - 1]
      : e.key === "ArrowDown" ? order[Math.min(order.length - 1, i + 10)]
      : e.key === "ArrowUp" ? order[Math.max(0, i - 10)]
      : e.key === "Home" ? order[0]
      : e.key === "End" ? order[order.length - 1]
      : undefined;
    if (next === undefined) return;
    e.preventDefault();
    setActive(next);
    refs.current.get(next)?.focus();
  }

  return (
    <div className="grid gap-4">
      <div className="grid gap-3" role="group" aria-label="Questions">
        {SECTIONS.map((s) => {
          const mine = cells.filter((c) => c.section === s.id);
          const main = mine.filter((c) => !c.bonus);
          const bonus = mine.filter((c) => c.bonus);
          const done = mine.filter((c) => c.state === "done" || c.state === "built" || c.state === "flagged").length;
          return (
            <div key={s.id} className="grid items-start gap-x-3 gap-y-1.5 sm:grid-cols-[8.5rem_1fr_3.5rem]">
              <div className="flex justify-between pt-1 text-sm font-medium">
                {s.label}
                <span className="font-normal text-muted-foreground tabular-nums sm:hidden">
                  {done}/{mine.length}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                {[...groups(main), ...(bonus.length ? [bonus] : [])].map((g, _, all) => (
                  <div key={g[0].number} className="flex items-center gap-[3px] sm:gap-1">
                    {g[0].bonus && all.length > 1 && <span aria-hidden className="mr-2 h-6 w-px bg-border" />}
                    {g.map((c) => (
                      <Cell key={c.number} c={c} live={live} show={show} active={active === c.number} refs={refs}
                        onActive={setActive} onKey={move} />
                    ))}
                  </div>
                ))}
              </div>
              <div className="hidden pt-1 text-right text-sm text-muted-foreground tabular-nums sm:block">
                {done}/{mine.length}
              </div>
            </div>
          );
        })}
      </div>

      <div aria-live="polite" className="min-h-12 rounded-sm border-t border-dashed pt-3 text-sm">
        {current && (
          <dl className="flex flex-wrap gap-x-6 gap-y-1">
            <div className="flex gap-1.5">
              <dt className="sr-only">Question</dt>
              <dd className="font-serif text-base font-medium">
                Q{current.number}
                {current.bonus && <span className="text-muted-foreground"> (bonus)</span>}
              </dd>
            </div>
            <Field label="Topic" value={current.topic} />
            <Field label="Type" value={current.qtype?.replaceAll("_", " ")} />
            <Field label="Difficulty" value={current.difficulty} />
            {show === "answer" && <Field label="Answer" value={current.answer} />}
            <Field
              label="Status"
              value={
                (live || current.state !== "writing" ? STATE_TEXT[current.state] : "Started, not finished") +
                (current.troubles ? `, ${current.troubles} ${current.troubles === 1 ? "warning" : "warnings"}` : "")
              }
            />
          </dl>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted-foreground">
        <Legend className="border border-input bg-card">Not started</Legend>
        {live && <Legend className="bg-highlight">Being written or checked</Legend>}
        <Legend className="bg-primary">Accepted</Legend>
        {cells.some((c) => c.state === "built") && <Legend className="hatch bg-primary">Built by code</Legend>}
        <Legend className="rounded-full border-2 border-destructive bg-card">Flagged for review</Legend>
        {caption && <span className="ml-auto">{caption}</span>}
      </div>
    </div>
  );
}

/** Questions in runs of ten, like an answer sheet. */
function groups(cells: LedgerCell[]): LedgerCell[][] {
  const out: LedgerCell[][] = [];
  for (let i = 0; i < cells.length; i += 10) out.push(cells.slice(i, i + 10));
  return out;
}

function Field({ label, value }: { label: string; value?: string }) {
  if (!value) return null;
  return (
    <div className="flex gap-1.5">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="first-letter:uppercase">{value}</dd>
    </div>
  );
}

function Legend({ className, children }: { className: string; children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden className={cn("size-3 rounded-[2px]", className)} />
      {children}
    </span>
  );
}

function Cell({
  c,
  live,
  show,
  active,
  refs,
  onActive,
  onKey,
}: {
  c: LedgerCell;
  live: boolean;
  show: "number" | "answer";
  active: boolean;
  refs: React.RefObject<Map<number, HTMLButtonElement>>;
  onActive: (n: number) => void;
  onKey: (e: React.KeyboardEvent, n: number) => void;
}) {
  const state = c.state === "writing" && !live ? "stalled" : c.state;
  const label = show === "answer" && c.answer && c.state !== "pending" ? c.answer : String(c.number);
  return (
    <button
      type="button"
      ref={(el) => {
        if (el) refs.current.set(c.number, el);
        else refs.current.delete(c.number);
      }}
      tabIndex={active ? 0 : -1}
      aria-label={`Question ${c.number}${c.bonus ? " (bonus)" : ""}: ${STATE_TEXT[c.state]}${c.answer ? `, answer ${c.answer}` : ""}`}
      onFocus={() => onActive(c.number)}
      onMouseEnter={() => onActive(c.number)}
      onClick={() => onActive(c.number)}
      onKeyDown={(e) => onKey(e, c.number)}
      className={cn(
        "ink-fill relative grid size-6 place-items-center rounded-[2px] text-[10px] sm:size-7 sm:text-[11px] leading-none font-medium tabular-nums select-none",
        "focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-card focus-visible:outline-none",
        show === "answer" && c.answer && c.state !== "pending" && "font-serif text-xs font-semibold sm:text-[13px]",
        state === "pending" && "border border-input bg-card text-muted-foreground",
        state === "writing" && "bg-highlight text-highlight-foreground",
        state === "stalled" && "border border-dashed border-foreground/50 bg-card text-foreground",
        state === "done" && "bg-primary text-primary-foreground",
        state === "built" && "hatch bg-primary text-primary-foreground",
        state === "flagged" && "rounded-full border-2 border-destructive bg-card text-destructive",
        active && "outline outline-1 outline-offset-2 outline-foreground/40",
      )}
    >
      {label}
    </button>
  );
}
