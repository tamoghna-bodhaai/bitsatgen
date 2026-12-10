"use client";

import Link from "next/link";
import { FileText, Pause, Play, RotateCw, Square } from "lucide-react";
import { useMemo, useState } from "react";
import useSWR from "swr";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { CostRuler } from "@/components/cost-ruler";
import { PipelineCounters } from "@/components/pipeline-counters";
import { buildCells, QuestionLedger } from "@/components/question-ledger";
import { RunLog } from "@/components/run-log";
import { ErrorNote, NotFound, Sheet } from "@/components/sheet";
import { StageTimeline } from "@/components/stage-timeline";
import { StatusMark } from "@/components/status-mark";
import { useJobEvents, useNow } from "@/hooks/use-job-events";
import { controlJob, useJobs } from "@/hooks/use-jobs";
import { ApiError, fetcher } from "@/lib/api";
import { ACTIVE, DEFAULT_CAP, LEVEL_LABEL, RESUMABLE } from "@/lib/constants";
import { dur, money } from "@/lib/format";
import type { JobSummary } from "@/lib/types";

export function RunView({ id }: { id: string }) {
  const { config, refresh } = useJobs();
  const { data: job, error, mutate } = useSWR<JobSummary>(`/api/jobs/${id}`, fetcher, {
    refreshInterval: (j) => (j && !ACTIVE.includes(j.status) ? 0 : 2000),
  });
  const run = useJobEvents(job || !error ? id : null, job?.resumes ?? 0);
  const live = !!job && ACTIVE.includes(job.status) && !run.terminal;
  const ticking = live && job?.status === "running";
  const now = useNow(ticking);
  const [busy, setBusy] = useState(false);

  const cells = useMemo(
    () =>
      buildCells((n) => {
        const st = run.questions.get(n);
        return st ? { state: st, troubles: run.troubles.get(n) } : run.troubles.has(n) ? { troubles: run.troubles.get(n) } : undefined;
      }, run.slots),
    [run.questions, run.troubles, run.slots],
  );

  if (error instanceof ApiError && error.status === 404) return <NotFound what="run" back={{ href: "/runs", label: "See all runs" }} />;
  if (error && !job) return <ErrorNote message={(error as Error).message} onRetry={() => mutate()} />;
  if (!job) return <RunSkeleton />;

  const cap = config?.budget_hard_cap ?? DEFAULT_CAP;
  const tNow = ticking ? Math.max(now, run.end) : run.end;
  const pausedFor = run.pausedTotal + (run.pausedAt ? tNow - run.pausedAt : 0);
  const elapsed = run.start ? tNow - run.start - pausedFor : job.active_s ?? 0;
  const c = run.counters;
  const overall =
    run.stage === "done" ? 100
    : run.stage === "rendering" ? 90 + (run.render.done / run.render.total) * 10
    : run.stage === "assembling" ? 89
    : c ? 3 + (c.accepted / c.total) * 85
    : run.stage ? 2 : 0;
  const status = run.terminal && ACTIVE.includes(job.status)
    ? ({ done: "done", error: "error", cancelled: "cancelled" } as const)[run.terminal.type as "done" | "error" | "cancelled"]
    : job.status;
  const paperId = job.paper_id ?? run.terminal?.paper_id;

  async function act(action: "pause" | "resume" | "stop") {
    setBusy(true);
    await controlJob(id, action);
    await Promise.all([mutate(), refresh()]);
    setBusy(false);
  }

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="grid gap-3">
          <h1 className="text-[1.625rem] leading-tight font-semibold tracking-[-0.02em] sm:text-[1.875rem]">
            {job.title || `Paper ${id.slice(0, 6)}`}
          </h1>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-sm text-muted-foreground">
            <StatusMark status={status} />
            <span>{LEVEL_LABEL[job.level]} difficulty</span>
            <span>{job.source === "cli" ? "Started from the command line" : "Started in the app"}</span>
            <span className="tabular-nums">Elapsed {dur(elapsed)}</span>
            {pausedFor >= 1 && <span className="tabular-nums">Paused {dur(pausedFor)}</span>}
          </div>
          {status === "interrupted" && (
            <p className="text-sm text-destructive">
              The server stopped during this run. Resume it to keep the questions already accepted and write the rest.
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {live && job.status === "running" && (
            <Button variant="outline" size="lg" disabled={busy} onClick={() => act("pause")}>
              <Pause aria-hidden /> Pause
            </Button>
          )}
          {live && job.status === "paused" && (
            <Button size="lg" disabled={busy} onClick={() => act("resume")}>
              <Play aria-hidden /> Resume
            </Button>
          )}
          {!live && RESUMABLE.includes(status) && (
            <Button size="lg" disabled={busy} onClick={() => act("resume")}>
              <RotateCw aria-hidden /> Resume run
            </Button>
          )}
          {live && (
            <AlertDialog>
              <AlertDialogTrigger asChild>
                <Button variant="destructive" size="lg" disabled={busy}>
                  <Square aria-hidden /> Stop
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>Stop this run?</AlertDialogTitle>
                  <AlertDialogDescription>
                    No paper is produced yet. The {money(run.cost, 4)} spent so far and the accepted questions are kept, so you can resume the run later.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Keep running</AlertDialogCancel>
                  <AlertDialogAction variant="destructive" onClick={() => act("stop")}>Stop run</AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          )}
          {paperId && (
            <Button asChild size="lg">
              <Link href={`/papers/${paperId}`}>
                <FileText aria-hidden /> Open paper
              </Link>
            </Button>
          )}
        </div>
      </div>

      {run.terminal?.type === "error" && <ErrorNote message={`The run failed: ${run.terminal.message ?? "unknown error"}`} />}

      <Sheet>
        <div className="grid gap-6 lg:grid-cols-[1fr_22rem] lg:gap-10">
          <StageTimeline stage={run.stage} stageStart={run.stageStart} now={tNow} live={live} />
          <CostRuler cost={run.cost || job.cost} cap={cap} />
        </div>
      </Sheet>

      <Sheet
        title="Question ledger"
        aside={
          <span className="text-sm text-muted-foreground">
            {c?.accepted ?? job.accepted} of {c?.total ?? job.total} accepted, {Math.round(overall)}% overall
          </span>
        }
      >
        <QuestionLedger cells={cells} live={live} />
      </Sheet>

      <div className="grid gap-6 lg:grid-cols-[22rem_1fr]">
        <Sheet title="Agents">
          <PipelineCounters c={c} render={run.render} />
        </Sheet>
        <Sheet title="Log">
          <RunLog events={run.events} start={run.start} />
        </Sheet>
      </div>
    </div>
  );
}

export function RunSkeleton() {
  return (
    <div className="grid gap-6" aria-busy>
      <div className="grid gap-3">
        <Skeleton className="h-9 w-72" />
        <Skeleton className="h-4 w-96 max-w-full" />
      </div>
      <Skeleton className="h-24 w-full rounded-2xl" />
      <Skeleton className="h-72 w-full rounded-2xl" />
      <div className="grid gap-6 lg:grid-cols-[22rem_1fr]">
        <Skeleton className="h-80" />
        <Skeleton className="h-80" />
      </div>
    </div>
  );
}
