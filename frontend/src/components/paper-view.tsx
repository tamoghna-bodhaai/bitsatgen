"use client";

import Link from "next/link";
import { Download, ExternalLink } from "lucide-react";
import { useMemo, useState } from "react";
import useSWR from "swr";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { buildCells, QuestionLedger } from "@/components/question-ledger";
import { ErrorNote, NotFound, Sheet } from "@/components/sheet";
import { ApiError, fetcher, fileUrl } from "@/lib/api";
import { LEVEL_LABEL, VARIANTS, type VariantId } from "@/lib/constants";
import { money, when } from "@/lib/format";
import type { PaperDetail } from "@/lib/types";
import { cn } from "@/lib/utils";

export function PaperView({ id }: { id: string }) {
  const { data: paper, error, mutate } = useSWR<PaperDetail>(`/api/papers/${id}`, fetcher);
  const [variant, setVariant] = useState<VariantId>("question_paper");
  const [show, setShow] = useState<"number" | "answer">("number");

  const cells = useMemo(() => {
    const byNum = new Map((paper?.questions ?? []).map((q) => [q.number, q]));
    return buildCells((n) => {
      const q = byNum.get(n);
      if (!q) return undefined;
      return {
        topic: q.topic,
        difficulty: q.difficulty,
        answer: q.answer,
        state: q.verified === false ? "flagged" : q.source === "generator" ? "built" : "done",
      };
    });
  }, [paper]);

  if (error instanceof ApiError && error.status === 404) return <NotFound what="paper" back={{ href: "/papers", label: "See all papers" }} />;
  if (error && !paper) return <ErrorNote message={(error as Error).message} onRetry={() => mutate()} />;
  if (!paper) return <PaperSkeleton />;

  const s = paper.stats ?? {};
  const spread = Object.entries(s.answer_distribution ?? {}).sort(([a], [b]) => a.localeCompare(b));
  const maxSpread = Math.max(1, ...spread.map(([, v]) => v));
  const review = s.unverified_numbers ?? [];

  return (
    <div className="grid gap-6">
      <div className="grid gap-2">
        <Link href="/papers" className="w-fit text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline">
          All papers
        </Link>
        <h1 className="font-serif text-3xl font-medium tracking-tight text-balance sm:text-[2rem]">{paper.title}</h1>
        <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted-foreground">
          <span>{LEVEL_LABEL[paper.level]} difficulty</span>
          <span>Created {when(paper.created_at)}</span>
          <span className="tabular-nums">Cost {money(paper.cost_usd, 4)}</span>
          <span className="tabular-nums">{s.llm?.calls ?? 0} model calls</span>
          <span className="tabular-nums">Seed {paper.seed}</span>
        </div>
      </div>

      {review.length > 0 && (
        <div role="note" className="rounded-sm border border-destructive/50 bg-card px-4 py-3 text-sm">
          <span className="font-medium text-destructive">Check before printing: </span>
          Q{review.join(", Q")} {review.length === 1 ? "wasn’t" : "weren’t"} confirmed by the independent solver or the arbiter.
        </div>
      )}

      <div className="grid items-start gap-6 lg:grid-cols-[1fr_20rem]">
        <Sheet title="Downloads">
          <ul className="divide-y">
            {VARIANTS.map((v) => (
              <li key={v.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0">
                <span className="flex-1 font-medium">{v.label}</span>
                <Button asChild variant="outline">
                  <a href={fileUrl(paper.id, `${v.id}.pdf`)} download>
                    <Download aria-hidden /> PDF
                  </a>
                </Button>
                <Button asChild variant="outline">
                  <a href={fileUrl(paper.id, `${v.id}.docx`)} download>
                    <Download aria-hidden /> Word
                  </a>
                </Button>
              </li>
            ))}
          </ul>
        </Sheet>

        <Sheet title="Checks">
          <dl className="grid gap-y-2 text-sm">
            {(
              [
                ["Verified by the blind solver", s.verified ?? 0],
                ["Built by code", s.generator_items ?? 0],
                ["Disputes settled", s.arbitrations ?? 0],
                ["Rewritten", s.regenerations ?? 0],
              ] as const
            ).map(([label, v]) => (
              <div key={label} className="flex items-baseline gap-2">
                <dt className="text-muted-foreground">{label}</dt>
                <span aria-hidden className="mb-1 flex-1 border-b border-dotted border-foreground/30" />
                <dd className="font-medium tabular-nums">{v}</dd>
              </div>
            ))}
          </dl>
          {spread.length > 0 && (
            <div className="mt-5 grid gap-2">
              <span className="text-sm text-muted-foreground">Answer key spread</span>
              <div className="flex items-end gap-3" role="img" aria-label={spread.map(([k, v]) => `${k}: ${v}`).join(", ")}>
                {spread.map(([k, v]) => (
                  <div key={k} className="grid flex-1 justify-items-center gap-1">
                    <span className="text-xs tabular-nums">{v}</span>
                    <div className="w-full rounded-[1px] bg-primary" style={{ height: `${(v / maxSpread) * 40}px` }} />
                    <span className="font-serif text-sm font-medium">{k}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Sheet>
      </div>

      {paper.questions?.length ? (
        <Sheet
          title="Question ledger"
          aside={
            <div className="flex gap-1" role="group" aria-label="Show in squares">
              {(["number", "answer"] as const).map((k) => (
                <button
                  key={k}
                  type="button"
                  aria-pressed={show === k}
                  onClick={() => setShow(k)}
                  className={cn(
                    "h-8 rounded-sm px-2.5 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                    show === k ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
                  )}
                >
                  {k === "number" ? "Numbers" : "Answers"}
                </button>
              ))}
            </div>
          }
        >
          <QuestionLedger cells={cells} live={false} show={show} />
        </Sheet>
      ) : null}

      <Sheet
        title="Preview"
        aside={
          <a
            href={`${fileUrl(paper.id, `${variant}.pdf`, true)}`}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
          >
            Open in a new tab <ExternalLink aria-hidden className="size-3.5" />
          </a>
        }
      >
        <div className="mb-3 flex flex-wrap gap-1" role="tablist" aria-label="Variant">
          {VARIANTS.map((v) => (
            <button
              key={v.id}
              type="button"
              role="tab"
              aria-selected={variant === v.id}
              aria-controls="preview-frame"
              onClick={() => setVariant(v.id)}
              className={cn(
                "h-9 rounded-sm px-3 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                variant === v.id ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              {v.label}
            </button>
          ))}
        </div>
        <iframe
          id="preview-frame"
          key={variant}
          title={`${VARIANTS.find((v) => v.id === variant)?.label} preview`}
          src={`${fileUrl(paper.id, `${variant}.pdf`, true)}#view=FitH`}
          className="h-[80vh] w-full rounded-sm border bg-white"
        />
      </Sheet>
    </div>
  );
}

export function PaperSkeleton() {
  return (
    <div className="grid gap-6" aria-busy>
      <div className="grid gap-3">
        <Skeleton className="h-4 w-20" />
        <Skeleton className="h-9 w-96 max-w-full" />
        <Skeleton className="h-4 w-80 max-w-full" />
      </div>
      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <Skeleton className="h-48" />
        <Skeleton className="h-48" />
      </div>
      <Skeleton className="h-64" />
    </div>
  );
}
