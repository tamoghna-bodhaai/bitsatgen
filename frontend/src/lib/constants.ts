import type { JobStatus, Level, SectionId } from "./types";

export const LEVELS: { id: Level; label: string; note: string }[] = [
  { id: "reference", label: "Reference", note: "Same difficulty mix as the 2025–26 BITSAT papers" },
  { id: "harder", label: "Harder", note: "More medium and hard items, more multi-concept questions" },
  { id: "hardest", label: "Hardest", note: "JEE Main upper band, close distractors, no easy PCM items" },
];

export const LEVEL_LABEL: Record<Level, string> = { reference: "Reference", harder: "Harder", hardest: "Hardest" };

/** Question numbers per section: the main block, then the bonus block (131–142). */
export const SECTIONS: { id: SectionId; label: string; short: string; main: [number, number]; bonus?: [number, number] }[] = [
  { id: "physics", label: "Physics", short: "Phy", main: [1, 30], bonus: [131, 134] },
  { id: "chemistry", label: "Chemistry", short: "Chem", main: [31, 60], bonus: [135, 138] },
  { id: "english", label: "English", short: "Eng", main: [61, 70] },
  { id: "reasoning", label: "Logical reasoning", short: "LR", main: [71, 90] },
  { id: "mathematics", label: "Mathematics", short: "Maths", main: [91, 130], bonus: [139, 142] },
];

export const STAGES: { id: string; label: string }[] = [
  { id: "planning", label: "Plan" },
  { id: "figures", label: "Figures" },
  { id: "writing", label: "Write & verify" },
  { id: "assembling", label: "Assemble" },
  { id: "rendering", label: "Render" },
  { id: "done", label: "Done" },
];

export const VARIANTS = [
  { id: "question_paper", label: "Question paper" },
  { id: "answer_key", label: "Answer key" },
  { id: "solutions", label: "With solutions" },
] as const;
export type VariantId = (typeof VARIANTS)[number]["id"];

export const STATUS_LABEL: Record<JobStatus, string> = {
  running: "Running",
  paused: "Paused",
  done: "Finished",
  error: "Failed",
  cancelled: "Stopped",
  interrupted: "Interrupted",
};

export const ACTIVE: JobStatus[] = ["running", "paused"];
/** Runs cut short that can be picked up again from where they stopped. */
export const RESUMABLE: JobStatus[] = ["interrupted", "error", "cancelled"];
export const TERMINAL_EVENTS = ["done", "error", "cancelled"];
export const MAX_RUNNING = 3;
export const DEFAULT_CAP = 0.38;
