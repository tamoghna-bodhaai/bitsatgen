"use client";

import { ArrowDown } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { SECTIONS } from "@/lib/constants";
import { dur } from "@/lib/format";
import type { JobEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

const SHOWN = ["log", "stage", "error", "render", "done", "paused", "resumed", "cancelled"];
const FILTERS: [string, string][] = [["all", "All"], ...SECTIONS.map((s) => [s.id, s.label] as [string, string]), ["warn", "Problems"]];

const isProblem = (e: JobEvent) => e.type === "error" || e.type === "cancelled" || e.level === "warn" || e.level === "error";

/** The agents' log, filterable by section or problems; follows new lines unless you scroll up. */
export function RunLog({ events, start }: { events: JobEvent[]; start: number }) {
  const [filter, setFilter] = useState("all");
  const [following, setFollowing] = useState(true);
  const box = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const autoTop = useRef(0); // where our own last scroll-to-bottom landed

  const lines = useMemo(
    () =>
      events
        .filter((e) => SHOWN.includes(e.type))
        .filter((e) =>
          filter === "all" ? true
          : filter === "warn" ? isProblem(e)
          : e.type !== "log" || e.section === filter,
        ),
    [events, filter],
  );

  useEffect(() => {
    const el = box.current;
    if (!el || !stick.current) return;
    el.scrollTop = el.scrollHeight;
    autoTop.current = el.scrollTop;
  }, [lines]);

  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Filter log">
        {FILTERS.map(([id, label]) => (
          <button
            key={id}
            type="button"
            aria-pressed={filter === id}
            onClick={() => setFilter(id)}
            className={cn(
              "h-8 rounded-sm px-2.5 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
              filter === id ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
            )}
          >
            {label}
          </button>
        ))}
        {!following && (
          <Button
            variant="outline"
            size="sm"
            className="ml-auto"
            onClick={() => {
              stick.current = true;
              setFollowing(true);
              if (box.current) {
                box.current.scrollTop = box.current.scrollHeight;
                autoTop.current = box.current.scrollTop;
              }
            }}
          >
            <ArrowDown aria-hidden /> Jump to latest
          </Button>
        )}
      </div>
      <div
        ref={box}
        tabIndex={0}
        role="log"
        aria-label="Agent log"
        onScroll={(ev) => {
          const el = ev.currentTarget;
          const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 30;
          // Content growing under an auto-scroll isn't the reader scrolling away: only moving up unpins.
          if (atBottom) stick.current = true;
          else if (el.scrollTop < autoTop.current - 2) stick.current = false;
          if (stick.current !== following) setFollowing(stick.current);
        }}
        className="h-[26rem] overflow-auto rounded-sm border bg-background/60 px-3 py-2 text-[13px] leading-relaxed focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        {lines.length === 0 && (
          <p className="py-6 text-center text-muted-foreground">
            {events.length === 0 ? "Waiting for the first agent message." : "Nothing in this view yet."}
          </p>
        )}
        {lines.map((e, i) => (
          <div
            key={i}
            className={cn(
              "grid grid-cols-[3.75rem_1fr] gap-x-3 py-0.5 sm:grid-cols-[3.75rem_7rem_1fr]",
              (e.type === "stage" || e.type === "done") && "mt-2 font-medium",
              e.level === "warn" && "text-destructive/90",
              (e.level === "error" || e.type === "error" || e.type === "cancelled") && "font-medium text-destructive",
            )}
          >
            <span className="text-muted-foreground tabular-nums">{e.ts && start ? dur(e.ts - start) : ""}</span>
            <span className="hidden truncate text-muted-foreground sm:block">{e.agent ?? e.stage ?? e.type}</span>
            <span className="min-w-0 break-words">{e.message}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
