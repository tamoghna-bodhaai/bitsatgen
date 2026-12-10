"use client";

import { useRouter } from "next/navigation";
import Link from "next/link";
import { useState, useSyncExternalStore } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { useBrands } from "@/components/brands-list";
import { useJobs } from "@/hooks/use-jobs";
import { api } from "@/lib/api";
import { LEVELS, MAX_RUNNING } from "@/lib/constants";
import type { Level } from "@/lib/types";
import { cn } from "@/lib/utils";

const noSubscribe = () => () => {};

export function NewPaperForm() {
  const router = useRouter();
  const { config, configError, jobs, claim, refresh } = useJobs();
  const [level, setLevel] = useState<Level>("reference");
  const [title, setTitle] = useState("");
  const [seed, setSeed] = useState("");
  const [headers, setHeaders] = useState(false);
  const { data: brands } = useBrands();
  const [picked, setBrandId] = useState<string | null>(null);
  // Default to the last brand used on this computer (most setters print for one institute).
  const remembered = useSyncExternalStore(
    noSubscribe,
    () => localStorage.getItem("brand_id") ?? "",
    () => "",
  );
  const brandId = picked ?? (brands?.some((b) => b.id === remembered) ? remembered : "");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const running = jobs?.filter((j) => j.status === "running").length ?? 0;
  const full = running >= MAX_RUNNING;
  const noKey = config && !config.api_key_configured;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const { job_id } = await api.create({
        level,
        title: title.trim() || null,
        show_section_headers: headers,
        seed: seed ? Number(seed) : null,
        brand_id: brandId || null,
      });
      localStorage.setItem("brand_id", brandId);
      claim(job_id);
      refresh();
      router.push(`/runs/${job_id}`);
    } catch (err) {
      setError((err as Error).message);
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-6" noValidate>
      <fieldset className="grid gap-2.5">
        <legend className="mb-2 text-sm font-medium">Difficulty</legend>
        {LEVELS.map((l) => (
          <label
            key={l.id}
            className={cn(
              "relative grid cursor-pointer grid-cols-[auto_1fr] items-start gap-x-3 rounded-lg border px-4 py-3 transition-colors",
              "has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring",
              level === l.id ? "border-primary/50 bg-accent/50" : "hover:border-primary/30 hover:bg-background",
            )}
          >
            <input
              type="radio"
              name="level"
              value={l.id}
              checked={level === l.id}
              onChange={() => setLevel(l.id)}
              className="peer sr-only"
            />
            <span
              aria-hidden
              className={cn(
                "mt-0.5 grid size-4 place-items-center rounded-full border border-input bg-card",
                level === l.id && "border-primary",
              )}
            >
              {level === l.id && <span className="size-2 rounded-full bg-primary" />}
            </span>
            <span className="grid gap-0.5">
              <span className="font-medium">{l.label}</span>
              <span className="text-sm text-muted-foreground">{l.note}</span>
            </span>
          </label>
        ))}
      </fieldset>

      <div className="grid gap-2">
        <Label htmlFor="title">Paper title</Label>
        <Input
          id="title"
          name="title"
          autoComplete="off"
          placeholder="BITSAT Practice Paper, Set 1"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          className="h-10"
        />
      </div>

      <div className="grid gap-2">
        <Label htmlFor="seed">
          Seed <span className="font-normal text-muted-foreground">(optional)</span>
        </Label>
        <Input
          id="seed"
          name="seed"
          inputMode="numeric"
          autoComplete="off"
          placeholder="Random"
          aria-describedby="seed-help"
          value={seed}
          onChange={(e) => setSeed(e.target.value.replace(/\D/g, ""))}
          className="h-10"
        />
        <p id="seed-help" className="text-sm text-muted-foreground">
          The same seed gives the same plan of topics and question types.
        </p>
      </div>

      <div className="grid gap-2">
        <Label htmlFor="brand">Branding</Label>
        <NativeSelect id="brand" value={brandId} onChange={(e) => setBrandId(e.target.value)} aria-describedby="brand-help">
          <option value="">None</option>
          {brands?.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </NativeSelect>
        <p id="brand-help" className="text-sm text-muted-foreground">
          Logo, header, footer and watermark.{" "}
          <Link href={brandId ? `/brands/${brandId}` : "/brands/new"} className="underline-offset-4 hover:text-primary hover:underline">
            {brandId ? "Edit this brand" : "Add a brand"}
          </Link>
        </p>
      </div>

      <div className="flex items-start gap-3">
        <Checkbox id="headers" checked={headers} onCheckedChange={(v) => setHeaders(v === true)} className="mt-0.5" />
        <div className="grid gap-0.5">
          <Label htmlFor="headers">Print section headings</Label>
          <p className="text-sm text-muted-foreground">The reference papers have none.</p>
        </div>
      </div>

      <div className="grid gap-3">
        <Button type="submit" size="lg" disabled={submitting || !config || !!noKey || full} className="h-10 w-full rounded-lg">
          {submitting ? "Starting…" : "Generate paper"}
        </Button>
        {noKey && (
          <p role="alert" className="text-sm text-destructive">
            The OpenRouter API key isn&rsquo;t set. Add OPENROUTER_API_KEY to backend/.env and restart the server.
          </p>
        )}
        {configError && !config && (
          <p role="alert" className="text-sm text-destructive">
            Can&rsquo;t reach the API server on port 8000. Start it with ./run.sh.
          </p>
        )}
        {full && (
          <p className="text-sm text-muted-foreground">
            {MAX_RUNNING} runs are already going. Start another when one finishes.
          </p>
        )}
        {error && (
          <p role="alert" className="text-sm text-destructive">
            Couldn&rsquo;t start the run: {error}
          </p>
        )}
        {config && !noKey && (
          <p className="text-sm text-muted-foreground">
            Spending stops at the {`$${config.budget_hard_cap.toFixed(2)}`} cap. You can watch it live and pause at any time.
          </p>
        )}
      </div>
    </form>
  );
}
