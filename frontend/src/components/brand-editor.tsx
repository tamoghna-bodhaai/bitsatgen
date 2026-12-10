"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronLeft, FileText, ImageUp, LayoutTemplate, Trash2, X } from "lucide-react";
import { type DragEvent, useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { toast } from "sonner";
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
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { BrandPagePreview } from "@/components/brand-page-preview";
import { ErrorNote, NotFound, Sheet } from "@/components/sheet";
import { api, ApiError, fetcher } from "@/lib/api";
import type { Band, Brand, BrandCatalogue, BrandTemplate, SlotContent, Watermark } from "@/lib/types";
import { cn } from "@/lib/utils";

const LOGO_TYPES = ["image/png", "image/jpeg", "image/webp", "image/svg+xml"];
const LOGO_MAX_BYTES = 1.5 * 1024 * 1024;

const DEFAULT_WATERMARK: Watermark = { kind: "none", text: "", placement: "diagonal", opacity: 0.08, size: "medium" };

function fromTemplate(t: BrandTemplate, base: Partial<Brand>): Brand {
  return {
    id: "",
    name: "",
    institute: "",
    tagline: "",
    logo: null,
    accent: "#1f2937",
    updated_at: "",
    ...base,
    template: t.id,
    masthead: t.masthead,
    header: { ...t.header },
    footer: { ...t.footer },
    // Keep the watermark text the user typed when switching templates.
    watermark: { ...DEFAULT_WATERMARK, ...t.watermark, text: base.watermark?.text ?? "" },
  };
}

export function BrandEditor({ id }: { id: string }) {
  const isNew = id === "new";
  const router = useRouter();
  const { data: catalogue, error: catError } = useSWR<BrandCatalogue>("/api/brand-templates", fetcher);
  const { data: saved, error: loadError } = useSWR<Brand>(isNew ? null : `/api/brands/${id}`, fetcher, { revalidateOnFocus: false });
  const [draft, setBrand] = useState<Brand | null>(null); // null until the first edit: show the saved brand
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<"layout" | "pdf">("layout");
  const [pdfUrl, setPdfUrl] = useState<string | null>(null);
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);

  // Start from the saved brand, or from the first template for a new one.
  const brand = draft ?? saved ?? (isNew && catalogue ? fromTemplate(catalogue.templates[0], {}) : null);

  useEffect(() => () => void (pdfUrl && URL.revokeObjectURL(pdfUrl)), [pdfUrl]);

  if (loadError instanceof ApiError && loadError.status === 404) return <NotFound what="brand" back={{ href: "/brands", label: "See all brands" }} />;
  if ((loadError || catError) && !brand) return <ErrorNote message={((loadError || catError) as Error).message} />;
  if (!brand || !catalogue) return <EditorSkeleton />;

  const set = (patch: Partial<Brand>) => {
    setBrand({ ...brand, ...patch });
    setPdfUrl(null);
  };
  const setBand = (which: "header" | "footer", patch: Partial<Band>) => set({ [which]: { ...brand[which], ...patch } });
  const setWm = (patch: Partial<Watermark>) => set({ watermark: { ...brand.watermark, ...patch } });

  const nameMissing = !brand.name.trim();
  const usesCustom = (b: Band) => [b.left, b.center, b.right].includes("custom");
  const usesLogo =
    brand.masthead.startsWith("logo") ||
    [brand.header, brand.footer].some((b) => [b.left, b.center, b.right].some((s) => s === "logo" || s === "logo_institute" || s === "logo_institute_tagline")) ||
    brand.watermark.kind === "logo";

  async function save() {
    if (!brand || nameMissing) {
      setError("Give the brand a name.");
      return;
    }
    setError(null);
    setSaving(true);
    try {
      const out = await api.saveBrand({ ...brand, name: brand.name.trim() });
      setBrand(out);
      toast.success(isNew ? "Brand saved" : "Changes saved");
      if (isNew) router.replace(`/brands/${out.id}`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    try {
      await api.deleteBrand(id);
      toast.success("Brand deleted");
      router.push("/brands");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function renderPdf() {
    if (!brand) return;
    setView("pdf");
    setPdfBusy(true);
    setPdfError(null);
    try {
      setPdfUrl(await api.brandPreview({ ...brand, name: brand.name.trim() || "Preview" }));
    } catch (e) {
      setPdfError((e as Error).message);
    } finally {
      setPdfBusy(false);
    }
  }

  return (
    <div className="grid gap-6">
      <div className="grid gap-3">
        <Link href="/brands" className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground underline-offset-4 hover:text-primary hover:underline">
          <ChevronLeft aria-hidden className="size-4" />
          All brands
        </Link>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <h1 className="text-[1.625rem] leading-tight font-semibold tracking-[-0.02em] sm:text-[1.875rem]">
            {isNew ? "New brand" : saved?.name || "Brand"}
          </h1>
          <div className="flex items-center gap-2">
            {!isNew && (
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button variant="ghost" className="text-muted-foreground">
                    <Trash2 aria-hidden /> Delete
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>Delete this brand?</AlertDialogTitle>
                    <AlertDialogDescription>
                      Papers already printed with it keep their branding. It won&rsquo;t be offered for new papers.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel>Keep brand</AlertDialogCancel>
                    <AlertDialogAction variant="destructive" onClick={remove}>
                      Delete brand
                    </AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
            )}
            <Button size="lg" onClick={save} disabled={saving}>
              {saving ? "Saving…" : isNew ? "Save brand" : "Save changes"}
            </Button>
          </div>
        </div>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[1fr_24rem] xl:grid-cols-[1fr_28rem]">
        <div className="grid gap-6">
          <Sheet title="Institute">
            <div className="grid gap-5 sm:grid-cols-2">
              <Field label="Brand name" htmlFor="b-name" hint="Shown when you pick a brand for a paper.">
                <Input
                  id="b-name"
                  value={brand.name}
                  onChange={(e) => set({ name: e.target.value })}
                  placeholder="Kota centre, 2027 mocks"
                  aria-invalid={!!error && nameMissing}
                  className="h-10"
                />
              </Field>
              <Field label="Institute name" htmlFor="b-inst">
                <Input id="b-inst" value={brand.institute} onChange={(e) => set({ institute: e.target.value })} placeholder="Vidya Institute of Science" className="h-10" />
              </Field>
              <Field label="Second line" htmlFor="b-tag" hint="Address, test series or campus. Printed under the name on page 1.">
                <Input id="b-tag" value={brand.tagline} onChange={(e) => set({ tagline: e.target.value })} placeholder="Mock Test Series 2027 · Kota" className="h-10" />
              </Field>
              <Field label="Brand colour" htmlFor="b-accent" hint="Institute name and rules. A dark colour prints best.">
                <div className="flex items-center gap-2">
                  <input
                    id="b-accent"
                    type="color"
                    value={brand.accent}
                    onChange={(e) => set({ accent: e.target.value })}
                    className="h-10 w-12 cursor-pointer rounded-lg border border-input bg-card p-1"
                  />
                  <Input
                    aria-label="Brand colour hex"
                    value={brand.accent}
                    onChange={(e) => /^#[0-9a-fA-F]{0,6}$/.test(e.target.value) && set({ accent: e.target.value })}
                    className="h-10 w-28 font-normal tabular-nums"
                  />
                </div>
              </Field>
              <LogoField logo={brand.logo} onChange={(logo) => set({ logo })} needed={usesLogo} />
            </div>
          </Sheet>

          <Sheet title="Layout template" aside={<span className="text-sm text-muted-foreground">Fills the positions below. You can change any of them.</span>}>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3" role="radiogroup" aria-label="Layout template">
              {catalogue.templates.map((t) => {
                const on = brand.template === t.id;
                return (
                  <button
                    key={t.id}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    onClick={() => set(fromTemplate(t, brand))}
                    className={cn(
                      "grid gap-2 rounded-lg border p-2.5 text-left transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                      on ? "border-primary/50 bg-accent/50" : "hover:border-primary/30 hover:bg-background",
                    )}
                  >
                    <BrandPagePreview
                      thumb
                      brand={{ ...brand, masthead: t.masthead, header: t.header, footer: t.footer, watermark: { ...DEFAULT_WATERMARK, ...t.watermark } }}
                      className="rounded-[3px] border"
                    />
                    <span className="text-sm font-medium">{t.label}</span>
                    <span className="text-[13px] leading-snug text-muted-foreground">{t.description}</span>
                  </button>
                );
              })}
            </div>
          </Sheet>

          <Sheet title="Positions">
            <div className="grid gap-6">
              <Field label="First page masthead" htmlFor="b-masthead" hint="Printed once, above the paper title.">
                <NativeSelect id="b-masthead" value={brand.masthead} onChange={(e) => set({ masthead: e.target.value as Brand["masthead"] })} className="sm:max-w-sm">
                  {catalogue.mastheads.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </NativeSelect>
              </Field>
              {(["header", "footer"] as const).map((which) => (
                <fieldset key={which} className="grid gap-3">
                  <legend className="mb-1 text-sm font-medium">{which === "header" ? "Header on every page" : "Footer on every page"}</legend>
                  <div className="grid gap-3 sm:grid-cols-3">
                    {(["left", "center", "right"] as const).map((pos) => (
                      <div key={pos} className="grid gap-1.5">
                        <Label htmlFor={`b-${which}-${pos}`} className="font-normal text-muted-foreground">
                          {pos === "left" ? "Left" : pos === "center" ? "Centre" : "Right"}
                        </Label>
                        <NativeSelect
                          id={`b-${which}-${pos}`}
                          value={brand[which][pos]}
                          onChange={(e) => setBand(which, { [pos]: e.target.value as SlotContent })}
                        >
                          {catalogue.slots.map((s) => (
                            <option key={s.id} value={s.id}>
                              {s.label}
                            </option>
                          ))}
                        </NativeSelect>
                      </div>
                    ))}
                  </div>
                  <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
                    {usesCustom(brand[which]) && (
                      <Input
                        aria-label={`${which === "header" ? "Header" : "Footer"} custom text`}
                        value={brand[which].custom_text}
                        maxLength={120}
                        onChange={(e) => setBand(which, { custom_text: e.target.value })}
                        placeholder="Confidential: not for circulation"
                        className="h-10 sm:max-w-sm"
                      />
                    )}
                    <label className="flex items-center gap-2 text-sm">
                      <Checkbox checked={brand[which].rule} onCheckedChange={(v) => setBand(which, { rule: v === true })} />
                      Rule {which === "header" ? "below" : "above"} it
                    </label>
                  </div>
                </fieldset>
              ))}
            </div>
          </Sheet>

          <Sheet title="Watermark">
            <div className="grid gap-5">
              <div className="flex flex-wrap gap-1.5" role="group" aria-label="Watermark">
                {(
                  [
                    ["none", "None"],
                    ["text", "Text"],
                    ["logo", "Logo"],
                  ] as const
                ).map(([k, label]) => (
                  <button key={k} type="button" aria-pressed={brand.watermark.kind === k} onClick={() => setWm({ kind: k })} className="chip">
                    {label}
                  </button>
                ))}
              </div>
              {brand.watermark.kind !== "none" && (
                <div className="grid gap-5 sm:grid-cols-2">
                  {brand.watermark.kind === "text" && (
                    <Field label="Text" htmlFor="b-wm-text" hint="Leave empty to use the institute name.">
                      <Input
                        id="b-wm-text"
                        value={brand.watermark.text}
                        maxLength={60}
                        onChange={(e) => setWm({ text: e.target.value })}
                        placeholder={brand.institute || "Confidential"}
                        className="h-10"
                      />
                    </Field>
                  )}
                  {brand.watermark.kind === "logo" && !brand.logo && (
                    <p className="text-sm text-muted-foreground sm:col-span-2">Upload a logo above to use it as the watermark.</p>
                  )}
                  <Field label="Placement" htmlFor="b-wm-place">
                    <NativeSelect id="b-wm-place" value={brand.watermark.placement} onChange={(e) => setWm({ placement: e.target.value as Watermark["placement"] })}>
                      <option value="diagonal">Centre, diagonal</option>
                      <option value="horizontal">Centre, level</option>
                      <option value="tiled">Repeated across the page</option>
                    </NativeSelect>
                  </Field>
                  <Field label="Size" htmlFor="b-wm-size">
                    <NativeSelect id="b-wm-size" value={brand.watermark.size} onChange={(e) => setWm({ size: e.target.value as Watermark["size"] })}>
                      <option value="small">Small</option>
                      <option value="medium">Medium</option>
                      <option value="large">Large</option>
                    </NativeSelect>
                  </Field>
                  <Field label="Strength" htmlFor="b-wm-opacity" hint="Keep it faint so questions stay easy to read.">
                    <div className="flex h-10 items-center gap-3">
                      <input
                        id="b-wm-opacity"
                        type="range"
                        min={0.02}
                        max={0.3}
                        step={0.01}
                        value={brand.watermark.opacity}
                        onChange={(e) => setWm({ opacity: Number(e.target.value) })}
                        className="flex-1 accent-primary"
                      />
                      <span className="w-10 text-right text-sm text-muted-foreground tabular-nums">{Math.round(brand.watermark.opacity * 100)}%</span>
                    </div>
                  </Field>
                </div>
              )}
            </div>
          </Sheet>
        </div>

        <Sheet
          title="Preview"
          className="lg:sticky lg:top-24"
          aside={
            <div className="flex gap-0.5 rounded-lg bg-muted p-0.5" role="group" aria-label="Preview">
              <button type="button" aria-pressed={view === "layout"} onClick={() => setView("layout")} className="chip">
                <LayoutTemplate aria-hidden className="mr-1.5 size-3.5" /> Layout
              </button>
              <button type="button" aria-pressed={view === "pdf"} onClick={() => (pdfUrl ? setView("pdf") : renderPdf())} className="chip">
                <FileText aria-hidden className="mr-1.5 size-3.5" /> Sample PDF
              </button>
            </div>
          }
        >
          {view === "layout" ? (
            <div className="grid gap-3">
              <div className="grid grid-cols-2 gap-3">
                <BrandPagePreview brand={brand} className="rounded-[3px] border" />
                <BrandPagePreview brand={brand} page={2} className="rounded-[3px] border" />
              </div>
              <p className="text-[13px] text-muted-foreground">Pages 1 and 2, to scale. The sample PDF shows the exact print.</p>
            </div>
          ) : (
            <div className="grid gap-3">
              {pdfBusy ? (
                <Skeleton className="aspect-[210/297] w-full" />
              ) : pdfError ? (
                <ErrorNote message={pdfError} onRetry={renderPdf} />
              ) : pdfUrl ? (
                <iframe title="Sample PDF" src={`${pdfUrl}#view=FitH&toolbar=0`} className="aspect-[210/297] w-full rounded-[3px] border bg-white" />
              ) : null}
              <Button variant="outline" onClick={renderPdf} disabled={pdfBusy}>
                {pdfBusy ? "Typesetting…" : "Render again"}
              </Button>
            </div>
          )}
        </Sheet>
      </div>
    </div>
  );
}

function Field({ label, htmlFor, hint, children }: { label: string; htmlFor: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="grid content-start gap-2">
      <Label htmlFor={htmlFor}>{label}</Label>
      {children}
      {hint && <p className="text-[13px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

function LogoField({ logo, onChange, needed }: { logo: string | null; onChange: (v: string | null) => void; needed: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [err, setErr] = useState<string | null>(null);

  function pick(file: File | undefined) {
    if (!file) return;
    if (!LOGO_TYPES.includes(file.type)) return setErr("Use a PNG, JPEG, WebP or SVG image.");
    if (file.size > LOGO_MAX_BYTES) return setErr("That image is over 1.5 MB. Export a smaller one.");
    setErr(null);
    const r = new FileReader();
    r.onload = () => onChange(String(r.result));
    r.readAsDataURL(file);
  }

  const [over, setOver] = useState(false);
  const depth = useRef(0);
  const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer.types).includes("Files");

  const dropProps = {
    onDragEnter: (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth.current += 1;
      setOver(true);
    },
    onDragOver: (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "copy";
    },
    onDragLeave: () => {
      depth.current = Math.max(0, depth.current - 1);
      if (depth.current === 0) setOver(false);
    },
    onDrop: (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth.current = 0;
      setOver(false);
      if (e.dataTransfer.files.length > 1) return setErr("Drop one image at a time.");
      pick(e.dataTransfer.files[0]);
    },
  };

  return (
    <div className="grid content-start gap-2 sm:col-span-2">
      <span className="text-sm font-medium">Logo</span>
      <div
        {...dropProps}
        className={cn(
          "-m-2 flex flex-wrap items-center gap-4 rounded-xl p-2 transition-colors",
          over && "bg-primary/5 outline-2 outline-dashed outline-primary/40",
        )}
      >
        <button
          type="button"
          onClick={() => input.current?.click()}
          aria-label={logo ? "Replace logo" : "Upload logo"}
          className={cn(
            "grid size-20 place-items-center rounded-lg border border-dashed bg-background p-2 transition-colors hover:border-primary/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            over && "border-primary/60",
          )}
        >
          {logo ? (
            // eslint-disable-next-line @next/next/no-img-element -- data URL from the user's upload
            <img src={logo} alt="" className="max-h-full max-w-full object-contain" />
          ) : (
            <ImageUp aria-hidden className={cn("size-6 text-muted-foreground/60", over && "text-primary")} />
          )}
        </button>
        <div className="grid gap-2">
          <div className="flex items-center gap-2">
            <Button type="button" variant="outline" onClick={() => input.current?.click()}>
              {logo ? "Replace" : "Upload logo"}
            </Button>
            {logo && (
              <Button type="button" variant="ghost" onClick={() => onChange(null)} className="text-muted-foreground">
                <X aria-hidden /> Remove
              </Button>
            )}
            <span className="text-[13px] text-muted-foreground">{over ? "Drop to use this image" : "or drag an image here"}</span>
          </div>
          <p className="text-[13px] text-muted-foreground">
            PNG, JPEG, WebP or SVG, up to 1.5 MB. A transparent background looks best.
            {needed && !logo && " The layout has logo positions, which stay empty until you add one."}
          </p>
        </div>
        <input ref={input} type="file" accept={LOGO_TYPES.join(",")} className="sr-only" tabIndex={-1} onChange={(e) => {
            pick(e.target.files?.[0]);
            e.target.value = "";
          }} />
      </div>
      {err && (
        <p role="alert" className="text-sm text-destructive">
          {err}
        </p>
      )}
    </div>
  );
}

function EditorSkeleton() {
  return (
    <div className="grid gap-6" aria-busy>
      <Skeleton className="h-4 w-24" />
      <Skeleton className="h-9 w-72" />
      <div className="grid gap-6 lg:grid-cols-[1fr_24rem]">
        <div className="grid gap-6">
          <Skeleton className="h-56" />
          <Skeleton className="h-80" />
        </div>
        <Skeleton className="h-[32rem]" />
      </div>
    </div>
  );
}
