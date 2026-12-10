"use client";

import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef } from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { api, fetcher, listFetcher } from "@/lib/api";
import type { Config, JobSummary } from "@/lib/types";

interface JobsContext {
  jobs: JobSummary[] | undefined;
  jobsError: Error | undefined;
  config: Config | undefined;
  configError: Error | undefined;
  refresh: () => Promise<unknown>;
  /** Mark a job started in this tab so it doesn't announce itself with a toast. */
  claim: (id: string) => void;
}

const Ctx = createContext<JobsContext | null>(null);

/**
 * Polls /api/jobs every 3 s so runs started from the CLI or another tab show up everywhere.
 * A newly seen run is announced with a toast rather than taking over the screen.
 */
export function JobsProvider({ children }: { children: React.ReactNode }) {
  const { data: jobs, error: jobsError, mutate } = useSWR<JobSummary[]>("/api/jobs", listFetcher, {
    refreshInterval: 3000,
    keepPreviousData: true,
  });
  const { data: config, error: configError } = useSWR<Config>("/api/config", fetcher, {
    revalidateOnFocus: false,
    shouldRetryOnError: true,
    errorRetryInterval: 4000,
  });
  const seen = useRef<Set<string> | null>(null);

  useEffect(() => {
    if (!jobs) return;
    if (seen.current === null) {
      seen.current = new Set(jobs.map((j) => j.id));
      return;
    }
    for (const j of jobs) {
      if (seen.current.has(j.id)) continue;
      seen.current.add(j.id);
      if (j.status !== "running") continue;
      toast(j.source === "cli" ? "A run started from the command line" : "A run started in another tab", {
        description: j.title || `Paper ${j.id.slice(0, 6)}`,
        action: (
          <Link href={`/runs/${j.id}`} className="ml-auto text-sm font-medium underline underline-offset-4">
            Watch
          </Link>
        ),
      });
    }
  }, [jobs]);

  const claim = useCallback((id: string) => {
    (seen.current ??= new Set()).add(id);
  }, []);

  const value = useMemo(
    () => ({ jobs, jobsError, config, configError, refresh: () => mutate(), claim }),
    [jobs, jobsError, config, configError, mutate, claim],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useJobs() {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useJobs must be used inside JobsProvider");
  return ctx;
}

export async function controlJob(id: string, action: "pause" | "resume" | "stop" | "delete") {
  try {
    await api.control(id, action);
    return true;
  } catch (e) {
    const verb = { pause: "pause", resume: "resume", stop: "stop", delete: "remove" }[action];
    toast.error(`Couldn't ${verb} the run`, { description: (e as Error).message });
    return false;
  }
}
