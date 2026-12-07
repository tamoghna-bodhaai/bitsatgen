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
}
