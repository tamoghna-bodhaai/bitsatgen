"use client";

import type { Band, Brand, SlotContent } from "@/lib/types";
import { cn } from "@/lib/utils";

/**
 * An A4 page drawn to scale: masthead, running header and footer, watermark, and grey lines for the questions.
 * `thumb` draws every element as a grey block (template tiles); otherwise real text is shown. Sizes use container
 * units, so the page scales with its box. The true output is the sample PDF the server renders.
 */
export function BrandPagePreview({
  brand,
  thumb = false,
  page = 1,
  className,
}: {
  brand: Pick<Brand, "institute" | "tagline" | "logo" | "masthead" | "header" | "footer" | "watermark" | "accent">;
  thumb?: boolean;
  page?: 1 | 2;
  className?: string;
}) {
  const accent = thumb ? "var(--muted-foreground)" : brand.accent;
  return (
    <div
      className={cn("relative aspect-[210/297] w-full overflow-hidden bg-white text-[#111] [container-type:inline-size]", className)}
      style={{ fontFamily: "'Times New Roman', 'Liberation Serif', serif" }}
      aria-hidden={thumb || undefined}
    >
      <WatermarkLayer brand={brand} thumb={thumb} accent={accent} />
      <div className="relative flex h-full flex-col px-[5.2cqw] pt-[3cqw] pb-[2.6cqw]">
        <BandRow band={brand.header} brand={brand} thumb={thumb} where="header" accent={accent} page={page} />
        <div className="mt-[2.5cqw] flex flex-1 flex-col">
          {page === 1 && <Masthead brand={brand} thumb={thumb} accent={accent} />}
          {page === 1 && (
            <div className="mb-[2cqw] grid justify-items-center gap-[0.6cqw] border-b border-[#222]/70 pb-[1.4cqw]">
              {thumb ? (
                <span className="h-[1.6cqw] w-[38%] rounded-[0.3cqw] bg-foreground/55" />
              ) : (
                <>
                  <b className="text-[3.4cqw] leading-none">Sample Practice Paper</b>
                  <span className="text-[2cqw]">Question Paper</span>
                </>
              )}
            </div>
          )}
          <Columns lines={page === 1 ? 15 : 22} />
        </div>
        <BandRow band={brand.footer} brand={brand} thumb={thumb} where="footer" accent={accent} page={page} />
      </div>
    </div>
  );
}

function Masthead({ brand, thumb, accent }: { brand: Parameters<typeof BrandPagePreview>[0]["brand"]; thumb: boolean; accent: string }) {
  const mode = brand.masthead;
  if (mode === "none") return null;
  const showLogo = mode !== "text_only" && (thumb || brand.logo);
  const logo = showLogo ? (
    thumb ? (
      <span className="size-[8cqw] shrink-0 rounded-[1cqw] bg-foreground/35" />
    ) : (
      // eslint-disable-next-line @next/next/no-img-element -- data URL from the user's upload
      <img src={brand.logo!} alt="" className="h-[8cqw] w-auto max-w-[22cqw] shrink-0 object-contain" />
    )
  ) : null;
  const text = thumb ? (
    <span className={cn("grid gap-[0.8cqw]", mode === "logo_center" || mode === "text_only" ? "justify-items-center" : mode === "logo_right" ? "justify-items-end" : "")}>
      <span className="h-[2cqw] w-[30cqw] rounded-[0.3cqw]" style={{ background: accent, opacity: 0.8 }} />
      <span className="h-[1.1cqw] w-[20cqw] rounded-[0.3cqw] bg-foreground/25" />
    </span>
  ) : (
    <span className="grid gap-[0.4cqw]">
      <b className="text-[4cqw] leading-tight" style={{ color: accent }}>
        {brand.institute || "Institute name"}
      </b>
      {brand.tagline && <span className="text-[2.2cqw] text-[#333]">{brand.tagline}</span>}
    </span>
  );
  return (
    <div
      className={cn(
        "mb-[1.4cqw] flex items-center gap-[2cqw] border-b-[0.35cqw] pb-[1.6cqw]",
        mode === "logo_left" && "text-left",
        mode === "logo_right" && "flex-row-reverse text-right",
        mode === "logo_center" && "flex-col text-center",
        mode === "text_only" && "justify-center text-center",
      )}
      style={{ borderColor: accent }}
    >
      {logo}
      {text}
    </div>
  );
}

const LOGO_SLOTS: SlotContent[] = ["logo", "logo_institute", "logo_institute_tagline"];
const NAME_SLOTS: SlotContent[] = ["institute", "logo_institute", "institute_tagline", "logo_institute_tagline"];
const TAG_SLOTS: SlotContent[] = ["tagline", "institute_tagline", "logo_institute_tagline"];

const SAMPLE_TEXT: Record<SlotContent, string> = {
  none: "",
  logo: "",
  institute: "",
  logo_institute: "",
  tagline: "",
  institute_tagline: "",
  logo_institute_tagline: "",
  paper_title: "Sample Practice Paper",
  variant: "Question Paper",
  custom: "",
  page: "",
  date: "8 December 2026",
};

function BandRow({
  band,
  brand,
  thumb,
  where,
  accent,
  page,
}: {
  band: Band;
  brand: Parameters<typeof BrandPagePreview>[0]["brand"];
  thumb: boolean;
  where: "header" | "footer";
  accent: string;
  page: number;
}) {
  const slots = [band.left, band.center, band.right];
  const empty = slots.every((s) => s === "none");
  if (empty) return <div className={where === "header" ? "h-[2.6cqw]" : "h-[2.6cqw]"} />;
  const aligns = ["justify-start text-left", "justify-center text-center", "justify-end text-right"];
  return (
    <div
      className={cn(
        "flex min-h-[2.6cqw] items-center gap-[2cqw] text-[1.75cqw] text-[#444]",
        band.rule && (where === "header" ? "border-b-[0.2cqw] pb-[0.8cqw]" : "mt-[1cqw] border-t-[0.2cqw] pt-[0.8cqw]"),
      )}
      style={band.rule ? { borderColor: accent } : undefined}
    >
      {slots.map((s, i) => (
        <div key={i} className={cn("flex min-w-0 flex-1 items-center gap-[1cqw] truncate", aligns[i])}>
          <Slot content={s} band={band} brand={brand} thumb={thumb} accent={accent} page={page} />
        </div>
      ))}
    </div>
  );
}

function Slot({
  content,
  band,
  brand,
  thumb,
  accent,
  page,
}: {
  content: SlotContent;
  band: Band;
  brand: Parameters<typeof BrandPagePreview>[0]["brand"];
  thumb: boolean;
  accent: string;
  page: number;
}) {
  if (content === "none") return null;
  const hasLogo = LOGO_SLOTS.includes(content);
  const hasName = NAME_SLOTS.includes(content);
  const hasTag = TAG_SLOTS.includes(content);
  if (thumb) {
    return (
      <>
        {hasLogo && <span className="size-[3cqw] shrink-0 rounded-[0.5cqw] bg-foreground/35" />}
        <span
          className={cn("h-[1.3cqw] rounded-[0.3cqw]", hasName ? (hasTag ? "w-[10cqw]" : "w-[16cqw]") : content === "page" ? "w-[8cqw]" : hasTag ? "w-[12cqw]" : "w-[14cqw]", content === "logo" && "hidden")}
          style={{ background: hasName ? accent : "var(--muted-foreground)", opacity: hasName ? 0.75 : 0.4 }}
        />
        {hasName && hasTag && <span className="h-[1.1cqw] w-[9cqw] rounded-[0.3cqw] bg-muted-foreground opacity-40" />}
      </>
    );
  }
  return (
    <>
      {hasLogo && brand.logo && (
        // eslint-disable-next-line @next/next/no-img-element -- data URL from the user's upload
        <img src={brand.logo} alt="" className="h-[3.4cqw] w-auto shrink-0" />
      )}
      {hasLogo && !brand.logo && content === "logo" && <span className="text-[#999] italic">logo</span>}
      {hasName && (
        <b className="truncate" style={{ color: accent }}>
          {brand.institute || "Institute name"}
        </b>
      )}
      {hasName && hasTag && <span className="text-[#888]">·</span>}
      {hasTag && <span className="truncate">{brand.tagline || "Second line"}</span>}
      {content === "custom" && <span className="truncate">{band.custom_text || "Custom text"}</span>}
      {content === "page" && <span>Page {page} / 2</span>}
      {SAMPLE_TEXT[content] && <span className="truncate">{SAMPLE_TEXT[content]}</span>}
    </>
  );
}

function WatermarkLayer({ brand, thumb, accent }: { brand: Parameters<typeof BrandPagePreview>[0]["brand"]; thumb: boolean; accent: string }) {
  const wm = brand.watermark;
  if (wm.kind === "none" || (wm.kind === "logo" && !brand.logo && !thumb)) return null;
  const text = wm.text.trim() || brand.institute.trim() || "Watermark";
  const tiled = wm.placement === "tiled";
  const angle = wm.placement === "diagonal" ? -45 : tiled ? -35 : 0;
  const base = { small: 0.65, medium: 1, large: 1.4 }[wm.size];
  const points = tiled
    ? Array.from({ length: 15 }, (_, k) => [((k % 3) + 0.5) / 3, (Math.floor(k / 3) + 0.5) / 5])
    : [[0.5, 0.5]];
  // Text size in cqw, shrunk so long names stay on the page (mirrors render/brand.py).
  const room = wm.placement === "diagonal" ? 144 : wm.placement === "horizontal" ? 87 : 28.5;
  const fs = Math.min((tiled ? 4.7 : 12) * base, room / (0.62 * Math.max(text.length, 1)));
  const logoW = (tiled ? 18.5 : 43.7) * base;
  return (
    <div className="pointer-events-none absolute inset-0" style={{ opacity: thumb ? 0.09 : wm.opacity }}>
      {points.map(([x, y], i) => (
        <div
          key={i}
          className="absolute"
          style={{ left: `${x * 100}%`, top: `${y * 100}%`, transform: `translate(-50%, -50%) rotate(${wm.kind === "logo" && wm.placement === "horizontal" ? 0 : angle}deg)` }}
        >
          {wm.kind === "text" ? (
            thumb ? (
              <span className="block h-[5cqw] rounded-[0.5cqw]" style={{ width: `${Math.min(text.length * fs * 0.62, room)}cqw`, background: accent }} />
            ) : (
              <b className="block whitespace-nowrap" style={{ fontSize: `${fs}cqw`, color: accent, lineHeight: 1 }}>
                {text}
              </b>
            )
          ) : thumb || !brand.logo ? (
            <span className="block aspect-square rounded-[3cqw] bg-foreground" style={{ width: `${logoW}cqw` }} />
          ) : (
            // eslint-disable-next-line @next/next/no-img-element -- data URL from the user's upload
            <img src={brand.logo} alt="" className="block h-auto object-contain" style={{ width: `${logoW}cqw` }} />
          )}
        </div>
      ))}
    </div>
  );
}

/** Two columns of grey lines standing in for questions. */
function Columns({ lines }: { lines: number }) {
  const widths = [92, 78, 86, 60, 95, 70, 84, 52, 90, 74];
  return (
    <div className="grid flex-1 grid-cols-2 gap-x-[4cqw] overflow-hidden">
      {[0, 1].map((c) => (
        <div key={c} className={cn("grid content-start gap-[1.45cqw]", c === 0 && "border-r border-[#333]/30 pr-[2cqw]")}>
          {Array.from({ length: lines }, (_, i) => (
            <span
              key={i}
              className="h-[0.9cqw] rounded-[0.2cqw] bg-[#111]/12"
              style={{ width: `${widths[(i + c * 3) % widths.length]}%`, marginTop: i % 4 === 0 && i ? "1.2cqw" : 0 }}
            />
          ))}
        </div>
      ))}
    </div>
  );
}
