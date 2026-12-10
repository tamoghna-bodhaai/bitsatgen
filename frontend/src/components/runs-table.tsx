"use client";

import Link from "next/link";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ErrorNote } from "@/components/sheet";
import { StatusMark } from "@/components/status-mark";
import { controlJob, useJobs } from "@/hooks/use-jobs";
import { ACTIVE, LEVEL_LABEL, STAGES } from "@/lib/constants";
import { LevelTag } from "@/components/papers-table";
import { money, when } from "@/lib/format";
import type { JobSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

const stageLabel = (s: string | null) => STAGES.find((x) => x.id === s)?.label ?? "Starting";

/** A run's progress as a thin ruled bar. */
export function MiniProgress({ j }: { j: JobSummary }) {
  const pct = j.status === "done" ? 100 : j.total ? (j.accepted / j.total) * 100 : 0;
  return (
    <div className="grid gap-1">
      <div className="h-1 w-full overflow-hidden rounded-full bg-muted">
        <div className={cn("h-full rounded-full", j.status === "done" ? "bg-success/70" : "bg-primary/80")} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs text-muted-foreground">
        {j.status === "done" ? "Paper ready" : `${stageLabel(j.stage)}, ${j.accepted} of ${j.total}`}
      </span>
    </div>
  );
}

/** Active runs, as compact rows linking to the live view. */
export function RunningNow() {
  const { jobs, jobsError, refresh } = useJobs();
  if (jobsError && !jobs) return <ErrorNote message={jobsError.message} onRetry={refresh} />;
  if (!jobs) return <Skeleton className="h-20 w-full rounded-xl" />;
  const active = jobs.filter((j) => ACTIVE.includes(j.status));
  if (!active.length)
    return (
      <p className="text-sm text-muted-foreground">
        Nothing running. Runs started from the command line (<code className="rounded bg-muted px-1.5 py-0.5 text-[13px] text-foreground">scripts/generate.py</code>) show up here
        too.
      </p>
    );
  return (
    <ul className="grid gap-2">
      {active.map((j) => (
        <li key={j.id}>
          <Link
            href={`/runs/${j.id}`}
            className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-3 rounded-lg border bg-card px-4 py-3 transition-colors hover:border-primary/30 hover:bg-background focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <span className="grid min-w-0 gap-0.5">
              <span className="truncate font-medium">{j.title || `Paper ${j.id.slice(0, 6)}`}</span>
              <span className="text-sm text-muted-foreground">
                {LEVEL_LABEL[j.level]}, {j.source === "cli" ? "from the command line" : "from the app"}
              </span>
            </span>
            <span className="grid justify-items-end gap-0.5">
              <StatusMark status={j.status} />
              <span className="text-sm text-muted-foreground">{money(j.cost)}</span>
            </span>
            <span className="col-span-2">
              <MiniProgress j={j} />
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function RunsTable() {
  const { jobs, jobsError, refresh } = useJobs();
  if (jobsError && !jobs) return <ErrorNote message={jobsError.message} onRetry={refresh} />;
  if (!jobs)
    return (
      <div className="grid gap-2">
        {Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-12 w-full rounded-lg" />)}
      </div>
    );
  if (!jobs.length)
    return (
      <p className="py-8 text-center text-muted-foreground">
        No runs yet. <Link href="/" className="font-medium text-primary underline-offset-4 hover:underline">Generate a paper</Link> to start one.
      </p>
    );
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Run</TableHead>
          <TableHead>Status</TableHead>
          <TableHead className="hidden md:table-cell">Progress</TableHead>
          <TableHead className="hidden sm:table-cell">Level</TableHead>
          <TableHead className="text-right">Cost</TableHead>
          <TableHead className="hidden lg:table-cell">Started</TableHead>
          <TableHead><span className="sr-only">Actions</span></TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {jobs.map((j) => (
          <TableRow key={j.id}>
            <TableCell className="max-w-[16rem]">
              <Link href={`/runs/${j.id}`} className="block truncate font-medium underline-offset-4 hover:text-primary hover:underline focus-visible:underline focus-visible:outline-none">
                {j.title || `Paper ${j.id.slice(0, 6)}`}
              </Link>
              <span className="text-xs text-muted-foreground">{j.source === "cli" ? "Command line" : "App"}</span>
            </TableCell>
            <TableCell><StatusMark status={j.status} /></TableCell>
            <TableCell className="hidden w-48 md:table-cell"><MiniProgress j={j} /></TableCell>
            <TableCell className="hidden sm:table-cell"><LevelTag level={j.level} /></TableCell>
            <TableCell className="text-right">{money(j.cost)}</TableCell>
            <TableCell className="hidden text-muted-foreground lg:table-cell">{when(j.started_at)}</TableCell>
            <TableCell className="w-12 text-right">
              {!ACTIVE.includes(j.status) && (
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Remove ${j.title || "run"} from the list`}
                  title="Remove from the list"
                  onClick={async () => {
                    await controlJob(j.id, "delete");
                    refresh();
                  }}
                >
                  <Trash2 aria-hidden />
                </Button>
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
