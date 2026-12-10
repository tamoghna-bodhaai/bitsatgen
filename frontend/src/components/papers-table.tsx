"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ErrorNote } from "@/components/sheet";
import { listFetcher } from "@/lib/api";
import { LEVEL_LABEL, LEVELS } from "@/lib/constants";
import { money, when } from "@/lib/format";
import type { Level, PaperMeta } from "@/lib/types";
import { cn } from "@/lib/utils";

export function usePapers() {
  return useSWR<PaperMeta[]>("/api/papers", listFetcher, { refreshInterval: 15000 });
}

export function PapersTable({ limit, filterable = false }: { limit?: number; filterable?: boolean }) {
  const { data, error, mutate } = usePapers();
  const [level, setLevel] = useState<Level | "all">("all");

  if (error && !data) return <ErrorNote message={(error as Error).message} onRetry={() => mutate()} />;
  if (!data)
    return (
      <div className="grid gap-2">
        {Array.from({ length: limit ?? 6 }, (_, i) => <Skeleton key={i} className="h-12 w-full rounded-lg" />)}
      </div>
    );
  if (!data.length)
    return <p className="py-6 text-sm text-muted-foreground">No papers yet. Generate your first one with the form.</p>;

  const rows = data.filter((p) => level === "all" || p.level === level).slice(0, limit);
  return (
    <div className="grid gap-4">
      {filterable && (
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by difficulty">
          {[{ id: "all" as const, label: "All" }, ...LEVELS].map((l) => (
            <button
              key={l.id}
              type="button"
              aria-pressed={level === l.id}
              onClick={() => setLevel(l.id)}
              className="chip"
            >
              {l.label}
              <span className="ml-1.5 tabular-nums opacity-70">
                {l.id === "all" ? data.length : data.filter((p) => p.level === l.id).length}
              </span>
            </button>
          ))}
        </div>
      )}
      {rows.length === 0 ? (
        <p className="py-6 text-sm text-muted-foreground">No papers at this difficulty yet.</p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Paper</TableHead>
              <TableHead className="hidden sm:table-cell">Level</TableHead>
              <TableHead className="hidden md:table-cell text-right">Verified</TableHead>
              <TableHead className="text-right">Cost</TableHead>
              <TableHead className="hidden lg:table-cell">Created</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((p) => (
              <TableRow key={p.id}>
                <TableCell className="max-w-[18rem]">
                  <Link
                    href={`/papers/${p.id}`}
                    className="block truncate font-medium underline-offset-4 hover:text-primary hover:underline focus-visible:underline focus-visible:outline-none"
                  >
                    {p.title}
                  </Link>
                </TableCell>
                <TableCell className="hidden sm:table-cell"><LevelTag level={p.level} /></TableCell>
                <TableCell className="hidden text-right tabular-nums md:table-cell">
                  {p.stats?.verified ?? "–"}
                  {!!p.stats?.unverified_numbers?.length && (
                    <span className="ml-1.5 text-destructive">{p.stats.unverified_numbers.length} to review</span>
                  )}
                </TableCell>
                <TableCell className="text-right">{money(p.cost_usd)}</TableCell>
                <TableCell className="hidden text-muted-foreground lg:table-cell">{when(p.created_at)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}

/** Difficulty as a quiet tag; the step up in tint tracks the step up in difficulty. */
export function LevelTag({ level }: { level: Level }) {
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center rounded-md px-2 text-[13px]",
        level === "reference" && "bg-muted text-muted-foreground",
        level === "harder" && "bg-accent text-accent-foreground",
        level === "hardest" && "bg-primary/10 text-accent-foreground",
      )}
    >
      {LEVEL_LABEL[level]}
    </span>
  );
}
