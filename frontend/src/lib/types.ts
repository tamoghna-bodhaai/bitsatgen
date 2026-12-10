export type Level = "reference" | "harder" | "hardest";
export type SectionId = "physics" | "chemistry" | "english" | "reasoning" | "mathematics";
export type JobStatus = "running" | "paused" | "done" | "error" | "cancelled" | "interrupted";

export interface Config {
  api_key_configured: boolean;
  writer_model: string;
  writer_fallback_model: string;
  verifier_model: string;
  budget_hard_cap: number;
}

export interface Counters {
  accepted: number;
  total: number;
  figures: number;
  written: number;
  writer_calls: number;
  critic_rejections: number;
  verify_calls: number;
  verifier_passes: number;
  verifier_rejections: number;
  arbitrations: number;
  regenerations: number;
  flagged: number;
}

export interface Slot {
  number: number;
  section: SectionId;
  topic: string;
  qtype?: string;
  difficulty: string;
  bonus: boolean;
}

/** One event from /api/jobs/{id}/events (the server replays every event since the job started). */
export interface JobEvent extends Partial<Counters> {
  type: string;
  ts?: number;
  cost?: number;
  agent?: string;
  level?: string;
  message?: string;
  stage?: string;
  section?: SectionId;
  done?: number;
  file?: string;
  paper_id?: string;
  numbers?: number[];
  flagged_numbers?: number[];
  slots?: Slot[];
}

export interface JobSummary {
  id: string;
  status: JobStatus;
  source: "web" | "cli";
  level: Level;
  title: string | null;
  started_at: number;
  finished_at: number | null;
  paper_id: string | null;
  error: string | null;
  stage: string | null;
  accepted: number;
  total: number;
  cost: number;
  paused_at?: number | null;
  paused_total?: number;
  active_s?: number;
  /** Times the run was picked up again after it stopped (reconnects the event stream). */
  resumes?: number;
}

export interface Stats {
  answer_distribution?: Record<string, number>;
  verified?: number;
  unverified_numbers?: number[];
  generator_items?: number;
  regenerations?: number;
  arbitrations?: number;
  llm?: { total_usd: number; calls: number };
}

export interface PaperQuestion {
  number: number;
  section: SectionId;
  topic: string;
  difficulty: string;
  bonus: boolean;
  answer: string;
  verified: boolean | null;
  source: "llm" | "generator";
}

export interface PaperMeta {
  id: string;
  title: string;
  level: Level;
  created_at: string;
  cost_usd: number;
  stats: Stats;
}

export interface PaperDetail extends PaperMeta {
  seed: number;
  questions?: PaperQuestion[];
  brand?: { id: string; name: string } | null;
  rendering?: boolean;
  rendered_at?: number | null;
  render_error?: string | null;
}

export type SlotContent =
  | "none"
  | "logo"
  | "institute"
  | "logo_institute"
  | "tagline"
  | "institute_tagline"
  | "logo_institute_tagline"
  | "paper_title"
  | "variant"
  | "custom"
  | "page"
  | "date";
export type MastheadMode = "none" | "logo_left" | "logo_center" | "logo_right" | "text_only";

/** A running header or footer: the three standard alignment positions. */
export interface Band {
  left: SlotContent;
  center: SlotContent;
  right: SlotContent;
  custom_text: string;
  rule: boolean;
}

export interface Watermark {
  kind: "none" | "text" | "logo";
  text: string;
  placement: "diagonal" | "horizontal" | "tiled";
  opacity: number;
  size: "small" | "medium" | "large";
}

export interface Brand {
  id: string;
  name: string;
  institute: string;
  tagline: string;
  logo: string | null;
  template: string;
  masthead: MastheadMode;
  header: Band;
  footer: Band;
  watermark: Watermark;
  accent: string;
  updated_at: string;
}

/** /api/brands lists brands without their logo bytes. */
export type BrandSummary = Omit<Brand, "logo"> & { has_logo: boolean };

export interface BrandTemplate {
  id: string;
  label: string;
  description: string;
  masthead: MastheadMode;
  header: Band;
  footer: Band;
  watermark: Partial<Watermark>;
}

export interface BrandCatalogue {
  templates: BrandTemplate[];
  slots: { id: SlotContent; label: string }[];
  mastheads: { id: MastheadMode; label: string }[];
}
