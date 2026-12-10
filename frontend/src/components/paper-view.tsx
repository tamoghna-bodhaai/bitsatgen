"use client";

import Link from "next/link";
import { ChevronLeft, Download, ExternalLink } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { useBrands } from "@/components/brands-list";
import { buildCells, QuestionLedger } from "@/components/question-ledger";
import { ErrorNote, NotFound, Sheet } from "@/components/sheet";
import { api, ApiError, fetcher, fileUrl } from "@/lib/api";
import { LEVEL_LABEL, VARIANTS, type VariantId } from "@/lib/constants";
import { money, when } from "@/lib/format";
import type { PaperDetail } from "@/lib/types";

export function PaperView({ id }: { id: string }) {
  const { data: paper, error, mutate } = useSWR<PaperDetail>(`/api/papers/${id}`, fetcher, {
    refreshInterval: (p) => (p?.rendering ? 1500 : 0), // poll while the files are re-typeset with a new brand
  });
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
  const rendering = !!paper.rendering;
  const v = paper.rendered_at ? `v=${paper.rendered_at}` : ""; // new files after a re-brand: skip the cached PDF
  const file = (name: string, inline = false) => {
    const url = fileUrl(paper.id, name, inline);
    return v ? `${url}${url.includes("?") ? "&" : "?"}${v}` : url;
  };

  return (
    <div className="grid gap-6">
      <div className="grid gap-3">
        <Link href="/papers" className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground underline-offset-4 hover:text-primary hover:underline">
          <ChevronLeft aria-hidden className="size-4" />
          All papers
        </Link>
        <h1 className="text-[1.625rem] leading-tight font-semibold tracking-[-0.02em] text-balance sm:text-[1.875rem]">{paper.title}</h1>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-sm text-muted-foreground">
          <span>{LEVEL_LABEL[paper.level]} difficulty</span>
          <span>Created {when(paper.created_at)}</span>
          <span>Cost {money(paper.cost_usd, 4)}</span>
          <span className="tabular-nums">{s.llm?.calls ?? 0} model calls</span>
          <span className="tabular-nums">Seed {paper.seed}</span>
        </div>
      </div>

      {review.length > 0 && (
        <div role="note" className="rounded-lg border border-destructive/25 bg-destructive/5 px-4 py-3 text-sm">
          <span className="font-medium text-destructive">Check before printing: </span>
          Q{review.join(", Q")} {review.length === 1 ? "wasn’t" : "weren’t"} confirmed by the independent solver or the arbiter.
        </div>
      )}

      <div className="grid items-start gap-6 lg:grid-cols-[1fr_20rem]">
        <Sheet title="Downloads">
          <BrandingRow paper={paper} rendering={rendering} onStarted={() => mutate()} />
          <ul className={cn("divide-y", rendering && "pointer-events-none opacity-50")} aria-busy={rendering}>
            {VARIANTS.map((vt) => (
              <li key={vt.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 py-3.5 first:pt-0 last:pb-0">
                <span className="flex-1 font-medium">{vt.label}</span>
                <Button asChild variant="outline">
                  <a href={file(`${vt.id}.pdf`)} download>
                    <Download aria-hidden /> PDF
                  </a>
                </Button>
                <Button asChild variant="outline">
                  <a href={file(`${vt.id}.docx`)} download>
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
                <span aria-hidden className="mb-1 flex-1 border-b border-dotted border-foreground/20" />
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
                    <span className="text-xs text-muted-foreground tabular-nums">{v}</span>
                    <div className="w-full max-w-10 rounded-[3px] bg-primary/70" style={{ height: `${(v / maxSpread) * 36}px` }} />
                    <span className="text-[13px] font-medium text-muted-foreground">{k}</span>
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
            <div className="flex gap-0.5 rounded-lg bg-muted p-0.5" role="group" aria-label="Show in squares">
              {(["number", "answer"] as const).map((k) => (
                <button
                  key={k}
                  type="button"
                  aria-pressed={show === k}
                  onClick={() => setShow(k)}
                  className="chip"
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
            href={file(`${variant}.pdf`, true)}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-sm text-muted-foreground underline-offset-4 hover:text-primary hover:underline"
          >
            Open in a new tab <ExternalLink aria-hidden className="size-3.5" />
          </a>
        }
      >
        <div className="mb-4 flex flex-wrap gap-1.5" role="tablist" aria-label="Variant">
          {VARIANTS.map((v) => (
            <button
              key={v.id}
              type="button"
              role="tab"
              aria-selected={variant === v.id}
              aria-controls="preview-frame"
              onClick={() => setVariant(v.id)}
              className="chip"
            >
              {v.label}
            </button>
          ))}
        </div>
        <iframe
          id="preview-frame"
          key={`${variant}${v}`}
          title={`${VARIANTS.find((v) => v.id === variant)?.label} preview`}
          src={`${file(`${variant}.pdf`, true)}#view=FitH`}
          className="h-[80vh] w-full rounded-lg border bg-white"
        />
      </Sheet>
    </div>
  );
}

/** Which brand the files carry, and re-typesetting them with another one (no model calls). */
function BrandingRow({ paper, rendering, onStarted }: { paper: PaperDetail; rendering: boolean; onStarted: () => void }) {
  const { data: brands } = useBrands();
  const current = paper.brand?.id ?? "";
  const [picked, setChoice] = useState<string | null>(null); // null: follow the paper's brand
  const choice = picked ?? current;
  const [busy, setBusy] = useState(false);
  const wasRendering = useRef(rendering);

  useEffect(() => {
    if (wasRendering.current && !rendering) {
      if (paper.render_error) toast.error(`Couldn’t re-typeset the files: ${paper.render_error}`);
      else toast.success("Files updated with the new branding");
    }
    wasRendering.current = rendering;
  }, [rendering, paper.render_error]);

  async function apply() {
    setBusy(true);
    try {
      await api.rebrand(paper.id, choice || null);
      setChoice(null);
      onStarted();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const deleted = paper.brand && brands && !brands.some((b) => b.id === paper.brand!.id);
  return (
    <div className="mb-4 grid gap-2 border-b pb-4">
      <Label htmlFor="paper-brand">Branding</Label>
      <div className="flex flex-wrap items-center gap-2">
        <NativeSelect id="paper-brand" value={choice} onChange={(e) => setChoice(e.target.value)} disabled={rendering} className="min-w-[14rem] flex-1">
          <option value="">None</option>
          {deleted && <option value={paper.brand!.id}>{paper.brand!.name} (deleted)</option>}
          {brands?.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </NativeSelect>
        <Button variant="outline" className="h-10" onClick={apply} disabled={busy || rendering || choice === current || (!!deleted && choice === paper.brand?.id)}>
          {rendering ? "Re-typesetting…" : "Apply"}
        </Button>
      </div>
      <p className="text-sm text-muted-foreground" aria-live="polite">
        {rendering
          ? "Typesetting the PDF and Word files again. This takes about half a minute."
          : choice !== current
            ? "Typesets all six files again with this branding. No model calls, no cost."
            : paper.brand
              ? (
                <>
                  Printed with <span className="text-foreground">{paper.brand.name}</span>.{" "}
                  {!deleted && (
                    <Link href={`/brands/${paper.brand.id}`} className="underline-offset-4 hover:text-primary hover:underline">
                      Edit brand
                    </Link>
                  )}
                </>
              )
              : "Printed without institute branding."}
      </p>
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
