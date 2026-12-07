"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ErrorNote } from "@/components/sheet";
import { fetcher } from "@/lib/api";
import { LEVEL_LABEL, LEVELS } from "@/lib/constants";
import { money, when } from "@/lib/format";
import type { Level, PaperMeta } from "@/lib/types";
import { cn } from "@/lib/utils";

export function usePapers() {
  return useSWR<PaperMeta[]>("/api/papers", fetcher, { refreshInterval: 15000 });
}

export function PapersTable({ limit, filterable = false }: { limit?: number; filterable?: boolean }) {
  const { data, error, mutate } = usePapers();
  const [level, setLevel] = useState<Level | "all">("all");

  if (error && !data) return <ErrorNote message={(error as Error).message} onRetry={() => mutate()} />;
  if (!data)
    return (
      <div className="grid gap-2">
        {Array.from({ length: limit ?? 6 }, (_, i) => <Skeleton key={i} className="h-11 w-full" />)}
      </div>
    );
  if (!data.length)
    return <p className="py-6 text-sm text-muted-foreground">No papers yet. Generate your first one with the form.</p>;

  const rows = data.filter((p) => level === "all" || p.level === level).slice(0, limit);
  return (
    <div className="grid gap-4">
      {filterable && (
        <div className="flex flex-wrap gap-1" role="group" aria-label="Filter by difficulty">
          {[{ id: "all" as const, label: "All" }, ...LEVELS].map((l) => (
            <button
              key={l.id}
              type="button"
              aria-pressed={level === l.id}
              onClick={() => setLevel(l.id)}
              className={cn(
                "h-9 rounded-sm px-3 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                level === l.id ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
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
                    className="block truncate font-serif text-[15px] font-medium underline-offset-4 hover:underline focus-visible:underline focus-visible:outline-none"
                  >
                    {p.title}
                  </Link>
                </TableCell>
                <TableCell className="hidden sm:table-cell">{LEVEL_LABEL[p.level]}</TableCell>
                <TableCell className="hidden text-right tabular-nums md:table-cell">
                  {p.stats?.verified ?? "–"}
                  {!!p.stats?.unverified_numbers?.length && (
                    <span className="ml-1.5 text-destructive">{p.stats.unverified_numbers.length} to review</span>
                  )}
                </TableCell>
                <TableCell className="text-right tabular-nums">{money(p.cost_usd)}</TableCell>
                <TableCell className="hidden text-muted-foreground lg:table-cell">{when(p.created_at)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
