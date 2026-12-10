import type { Brand, Config, JobSummary, Level, PaperDetail, PaperMeta } from "./types";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

/** FastAPI errors: a string, or a list of validation problems ({loc, msg}). */
function errorText(detail: unknown): string | null {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => {
        const field = d.loc?.filter((x) => x !== "body").join(" ");
        return field ? `${field}: ${d.msg}` : d.msg;
      })
      .join("; ");
  }
  return null;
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
    throw new ApiError(errorText(detail) ?? `${r.status} ${r.statusText}`, r.status);
  }
  return r.json() as Promise<T>;
}

/** SWR fetcher. */
export const fetcher = <T,>(url: string) => request<T>(url);

const WRONG_SERVER =
  "Something else is answering on the API port: it isn't this app's server. Stop it, or start this app with API_PORT set to a free port (API_PORT=8001 ./run.sh).";

/** SWR fetcher for endpoints that return a list: a non-list means another app holds the API port. */
export const listFetcher = async <T,>(url: string) => {
  const data = await request<T[]>(url);
  if (!Array.isArray(data)) throw new ApiError(WRONG_SERVER, 200);
  return data;
};

export const api = {
  config: () => request<Config>("/api/config"),
  jobs: () => request<JobSummary[]>("/api/jobs"),
  papers: () => request<PaperMeta[]>("/api/papers"),
  paper: (id: string) => request<PaperDetail>(`/api/papers/${id}`),
  create: (body: {
    level: Level;
    title: string | null;
    show_section_headers: boolean;
    seed: number | null;
    brand_id: string | null;
  }) =>
    request<{ job_id: string }>("/api/papers", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  saveBrand: (brand: Brand) =>
    request<Brand>(brand.id ? `/api/brands/${brand.id}` : "/api/brands", {
      method: brand.id ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(brand),
    }),
  deleteBrand: (id: string) => request<unknown>(`/api/brands/${id}`, { method: "DELETE" }),
  rebrand: (paperId: string, brandId: string | null) =>
    request<unknown>(`/api/papers/${paperId}/brand`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ brand_id: brandId }),
    }),
  /** A two-page sample paper typeset with an unsaved brand, as a blob URL. */
  brandPreview: async (brand: Brand) => {
    let r: Response;
    try {
      r = await fetch("/api/brands/preview.pdf", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(brand),
      });
    } catch {
      throw new ApiError("Can't reach the API server. Start it with ./run.sh.", 0);
    }
    if (!r.ok) {
      const body = await r.json().catch(() => null);
      throw new ApiError(errorText(body?.detail) ?? `${r.status} ${r.statusText}`, r.status);
    }
    return URL.createObjectURL(await r.blob());
  },
  control: (id: string, action: "pause" | "resume" | "stop" | "delete") =>
    request<unknown>(action === "delete" ? `/api/jobs/${id}` : `/api/jobs/${id}/${action}`, {
      method: action === "delete" ? "DELETE" : "POST",
    }),
};

export const fileUrl = (paperId: string, name: string, inline = false) =>
  `/api/papers/${paperId}/files/${name}${inline ? "?inline=true" : ""}`;
