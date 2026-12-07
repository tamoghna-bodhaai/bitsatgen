import type { Config, JobSummary, Level, PaperDetail, PaperMeta } from "./types";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(url, init);
  } catch {
    throw new ApiError("Can't reach the API server on port 8000. Start it with ./run.sh.", 0);
  }
  if (!r.ok) {
    const body = await r.json().catch(() => null);
    const detail = body?.detail;
    if (r.status >= 500 && !detail) throw new ApiError("Can't reach the API server on port 8000. Start it with ./run.sh.", r.status);
    throw new ApiError(typeof detail === "string" ? detail : `${r.status} ${r.statusText}`, r.status);
  }
  return r.json() as Promise<T>;
}

/** SWR fetcher. */
export const fetcher = <T,>(url: string) => request<T>(url);

export const api = {
  config: () => request<Config>("/api/config"),
  jobs: () => request<JobSummary[]>("/api/jobs"),
  papers: () => request<PaperMeta[]>("/api/papers"),
  paper: (id: string) => request<PaperDetail>(`/api/papers/${id}`),
  create: (body: { level: Level; title: string | null; show_section_headers: boolean; seed: number | null }) =>
    request<{ job_id: string }>("/api/papers", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  control: (id: string, action: "pause" | "resume" | "stop" | "delete") =>
    request<unknown>(action === "delete" ? `/api/jobs/${id}` : `/api/jobs/${id}/${action}`, {
      method: action === "delete" ? "DELETE" : "POST",
    }),
};

export const fileUrl = (paperId: string, name: string, inline = false) =>
  `/api/papers/${paperId}/files/${name}${inline ? "?inline=true" : ""}`;
