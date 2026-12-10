import { Check } from "lucide-react";
import { STAGES } from "@/lib/constants";
import { dur } from "@/lib/format";
import { cn } from "@/lib/utils";

/** The pipeline stages as a worked sequence: ticked when done, highlighted while live, with time spent in each. */
export function StageTimeline({
  stage,
  stageStart,
  now,
  live,
}: {
  stage: string;
  stageStart: Record<string, number>;
  now: number;
  live: boolean;
}) {
  const idx = STAGES.findIndex((s) => s.id === stage);
  return (
    <ol className="grid grid-cols-3 gap-x-2 gap-y-4 sm:flex sm:items-start sm:gap-0">
      {STAGES.map((s, i) => {
        const past = i < idx || stage === "done";
        const current = i === idx && stage !== "done";
        const t0 = stageStart[s.id];
        const next = STAGES.slice(i + 1).map((x) => stageStart[x.id]).find(Boolean);
        const took = t0 ? (next ?? now) - t0 : 0;
        return (
          <li key={s.id} className="flex min-w-0 flex-1 items-start" aria-current={current ? "step" : undefined}>
            <div className="grid min-w-0 gap-0.5">
              <span
                className={cn(
                  "inline-flex w-fit items-center gap-1.5 text-sm",
                  past && "text-foreground",
                  current && (live ? "highlighter px-1 font-medium" : "font-medium underline decoration-dashed underline-offset-4"),
                  !past && !current && "text-muted-foreground",
                )}
              >
                {past && s.id !== "done" && (
                  <span aria-hidden className="grid size-4 place-items-center rounded-full bg-success/15 text-success">
                    <Check className="size-2.5" strokeWidth={3.5} />
                  </span>
                )}
                {s.label}
                {past && <span className="sr-only">(done)</span>}
              </span>
              <span className="min-h-4 text-xs text-muted-foreground tabular-nums">
                {t0 && s.id !== "done" ? dur(took) : ""}
              </span>
            </div>
            {i < STAGES.length - 1 && (
              <span aria-hidden className={cn("mx-3 mt-2.5 hidden h-px flex-1 sm:block", past ? "bg-success/30" : "bg-border")} />
            )}
          </li>
        );
      })}
    </ol>
  );
}
