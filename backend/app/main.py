"""FastAPI app: start generations, stream agent progress over SSE, serve previews and downloads."""
from __future__ import annotations

import asyncio
import json
import re
import secrets
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from . import config
from .agents.orchestrator import Orchestrator
from .llm.openrouter import CostLedger, OpenRouterClient
from .models import Brand, GenerationRequest
from .render import brand as branding
from .render import render_all, render_sample_pdf
from .render.html import VARIANTS, render_html
from .store import Store

app = FastAPI(title="BITSAT Paper Generator")
store = Store()
app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")

ALLOWED_FILES = {f"{v}.{ext}" for v in VARIANTS for ext in ("pdf", "docx")} | {"paper.json"}


ACTIVE = ("running", "paused")  # a job in one of these states has a live task
RESUMABLE = ("interrupted", "error", "cancelled")  # cut short: picks up from its checkpoint (or its logged plan)
PERSIST_EVERY_S = 5.0


@dataclass
class Job:
    id: str
    request: GenerationRequest
    status: str = "running"  # running | paused | done | error | cancelled | interrupted (server restarted mid-run)
    events: list[dict] | None = field(default_factory=list)  # None: a past job whose log is still in the database
    cond: asyncio.Condition = field(default_factory=asyncio.Condition)
    paper_id: str | None = None
    error: str | None = None
    source: str = "web"  # web | cli
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    paused_at: float | None = None
    paused_total: float = 0.0
    task: asyncio.Task | None = None
    client: OpenRouterClient | None = None
    stored: dict | None = None  # summary loaded from the database (past jobs)
    saved_at: float = 0.0
    resumes: int = 0  # times the run was picked up again after it stopped
    orch: Orchestrator | None = None

    def summary(self) -> dict:
        if self.events is None and self.stored is not None:
            return self.stored
        last = {}
        for ev in reversed(self.events or []):
            if ev["type"] == "counters" and "counters" not in last:
                last["counters"] = ev
            if ev["type"] == "stage" and "stage" not in last:
                last["stage"] = ev["stage"]
            if "counters" in last and "stage" in last:
                break
        now = time.time()
        paused = self.paused_total + (now - self.paused_at if self.paused_at else 0)
        return {
            "id": self.id, "status": self.status, "source": self.source, "level": self.request.level,
            "title": self.request.title, "started_at": self.started_at, "finished_at": self.finished_at,
            "paper_id": self.paper_id, "error": self.error, "stage": last.get("stage"),
            "accepted": last.get("counters", {}).get("accepted", 0), "total": last.get("counters", {}).get("total", 142),
            "cost": self.events[-1].get("cost", 0) if self.events else 0,
            "paused_at": self.paused_at, "paused_total": round(paused, 1),
            "active_s": round((self.finished_at or now) - self.started_at - paused, 1),
            "resumes": self.resumes,
        }

    def persist(self, with_events: bool = True) -> None:
        self.saved_at = time.time()
        try:
            store.save_job(self.id, self.started_at, self.summary(), self.request.model_dump_json(),
                           self.events if with_events and self.events is not None else None)
        except Exception:  # never let bookkeeping break a generation
            traceback.print_exc()


JOBS: dict[str, Job] = {}


def _load_jobs() -> None:
    """Past runs survive a restart; a run that was live when the server stopped is marked interrupted."""
    for summ, req in reversed(store.list_jobs(50)):
        try:
            request = GenerationRequest.model_validate_json(req)
        except Exception:
            continue
        job = Job(id=summ["id"], request=request, status=summ.get("status", "error"), events=None, stored=summ,
                  paper_id=summ.get("paper_id"), error=summ.get("error"), source=summ.get("source", "web"),
                  started_at=summ.get("started_at", 0), finished_at=summ.get("finished_at"),
                  paused_total=summ.get("paused_total") or 0.0, resumes=summ.get("resumes") or 0)
        if job.status in ACTIVE:
            job.status = summ["status"] = "interrupted"
            job.error = summ["error"] = "server stopped during generation"
            job.finished_at = summ["finished_at"] = (summ.get("started_at", 0) + (summ.get("active_s") or 0)
                                                     + (summ.get("paused_total") or 0))
            summ["paused_at"] = None
            job.persist(with_events=False)
        JOBS[job.id] = job


_load_jobs()


async def _push(job: Job, ev: dict) -> None:
    async with job.cond:
        job.events.append(ev)
        job.cond.notify_all()
    if time.time() - job.saved_at > PERSIST_EVERY_S:
        job.persist()


async def _finish(job: Job, status: str, ev: dict) -> None:
    job.status = status
    job.finished_at = time.time()
    if job.paused_at:
        job.paused_total += job.finished_at - job.paused_at
        job.paused_at = None
    await _push(job, {"ts": job.finished_at, **ev})
    job.persist()


async def _run(job: Job, checkpoint: dict | None = None, spent: float = 0.0) -> None:
    """checkpoint/spent: a resumed run keeps the earlier plan and questions, and its earlier spend counts toward the cap."""
    ledger = CostLedger()
    llm = (checkpoint or {}).get("llm") or {}
    ledger.total = max(spent, llm.get("total_usd", 0.0))
    ledger.calls = llm.get("calls", 0)
    ledger.prompt_tokens = llm.get("prompt_tokens", 0)
    ledger.completion_tokens = llm.get("completion_tokens", 0)
    ledger.by_agent = dict(llm.get("by_agent", {}))
    client = None
    orch = None
    try:
        client = job.client = OpenRouterClient(ledger)
        orch = job.orch = Orchestrator(store, emit=lambda ev: _push(job, ev), client=client, checkpoint=checkpoint,
                                       on_checkpoint=lambda st: store.save_checkpoint(job.id, st))
        paper = await orch.run(job.request, job.id)
        if job.request.brand_id:
            paper.brand = store.get_brand(job.request.brand_id)
            if not paper.brand:
                await _push(job, {"type": "log", "agent": "Renderer", "level": "warn", "ts": time.time(), "cost": round(ledger.total, 5),
                                  "message": "The chosen brand was deleted: rendering without branding"})
        store.save_paper(paper)
        await _push(job, {"type": "stage", "stage": "rendering", "message": "Rendering PDF and DOCX (3 variants)",
                          "cost": round(ledger.total, 5), "ts": time.time()})

        async def render_emit(ev: dict) -> None:
            ev.update(cost=round(ledger.total, 5), ts=time.time())
            await _push(job, ev)

        result = await render_all(paper, config.OUTPUT_DIR / paper.id, emit=render_emit)
        paper.stats["katex_errors"] = result["katex_errors"]
        store.save_paper(paper)
        job.paper_id = paper.id
        store.delete_checkpoint(job.id)
        await _finish(job, "done", {"type": "done", "paper_id": paper.id, "cost": paper.cost_usd, "stats": paper.stats,
                                    "files": result["files"], "message": "Paper ready"})
    except asyncio.CancelledError:
        if orch:
            orch.save_checkpoint(force=True)
        await _finish(job, "cancelled", {"type": "cancelled", "level": "error", "cost": round(ledger.total, 5),
                                         "message": f"Stopped by user (spent ${ledger.total:.4f})"})
    except Exception as e:  # report every failure to the UI
        job.error = f"{type(e).__name__}: {e}"
        traceback.print_exc()
        if orch:
            orch.save_checkpoint(force=True)
        await _finish(job, "error", {"type": "error", "message": job.error, "cost": round(ledger.total, 5)})
    finally:
        job.client = job.orch = None
        if client:
            await client.aclose()


@app.on_event("shutdown")
async def _save_live_runs() -> None:
    """A clean shutdown keeps every live run's latest questions; the next start marks them interrupted (resumable)."""
    for job in JOBS.values():
        if job.status in ACTIVE and job.orch:
            job.orch.save_checkpoint(force=True)
            job.persist()


@app.get("/api/config")
async def get_config():
    return {
        "api_key_configured": bool(config.OPENROUTER_API_KEY),
        "writer_model": config.WRITER_MODEL,
        "writer_fallback_model": config.WRITER_FALLBACK_MODEL or config.WRITER_MODEL,
        "verifier_model": config.VERIFIER_MODEL,
        "budget_hard_cap": config.BUDGET_HARD_CAP,
        "levels": ["reference", "harder", "hardest"],
    }


@app.post("/api/papers")
async def create_paper(req: GenerationRequest, source: str = "web"):
    if not config.OPENROUTER_API_KEY:
        raise HTTPException(400, "OPENROUTER_API_KEY is not configured in backend/.env")
    if sum(1 for j in JOBS.values() if j.status == "running") >= 3:
        raise HTTPException(429, "too many generations running")
    jid = secrets.token_hex(6)
    job = Job(id=jid, request=req, source="cli" if source == "cli" else "web")
    JOBS[jid] = job
    job.persist()
    job.task = asyncio.create_task(_run(job))
    return {"job_id": jid}


@app.get("/api/jobs")
async def list_jobs():
    """Running and recent jobs from any client (web UI or CLI), newest first."""
    return [j.summary() for j in sorted(JOBS.values(), key=lambda j: j.started_at, reverse=True)[:50]]


def _job(jid: str) -> Job:
    job = JOBS.get(jid)
    if not job:
        raise HTTPException(404, "unknown job")
    return job


@app.post("/api/jobs/{jid}/pause")
async def pause_job(jid: str):
    """Hold the job: LLM calls already in flight finish (and are paid for); no new call starts until resume."""
    job = _job(jid)
    if job.status != "running" or not job.client:
        raise HTTPException(409, f"job is {job.status}")
    job.client.gate.clear()
    job.status, job.paused_at = "paused", time.time()
    await _push(job, {"type": "paused", "ts": job.paused_at, "cost": round(job.client.ledger.total, 5),
                      "level": "warn", "message": "Paused: calls in flight will finish, no new calls start"})
    job.persist()
    return job.summary()


_SEED = re.compile(r"seed=(\d+)")


async def _restart(job: Job) -> dict:
    """Pick up a run that stopped (server restart, error, stop) under the same id. With a checkpoint its accepted
    questions are kept; a run from before checkpoints restarts from its logged plan (same seed, same slots)."""
    if sum(1 for j in JOBS.values() if j.status == "running") >= 3:
        raise HTTPException(429, "too many generations running")
    if not config.OPENROUTER_API_KEY:
        raise HTTPException(400, "OPENROUTER_API_KEY is not configured in backend/.env")
    if job.events is None:
        job.events = store.job_events(job.id)
    checkpoint = store.get_checkpoint(job.id)
    if checkpoint is None and job.request.seed is None:
        seed = next((int(m.group(1)) for ev in job.events if ev.get("type") == "stage"
                     and (m := _SEED.search(ev.get("message", "")))), None)
        if seed is not None:
            job.request = job.request.model_copy(update={"seed": seed})
    spent = max((ev.get("cost") or 0 for ev in job.events), default=0.0)
    now = time.time()
    stopped = job.events[-1]["ts"] if job.events and job.events[-1].get("ts") else (job.finished_at or now)
    why = {"interrupted": "the server stopped", "error": "the run failed", "cancelled": "the run was stopped"}[job.status]
    job.paused_total += max(0.0, now - stopped)  # time stopped counts as paused, not as working time
    job.status, job.finished_at, job.paused_at, job.error, job.stored = "running", None, None, None, None
    job.resumes += 1
    await _push(job, {"type": "paused", "ts": stopped, "cost": spent, "level": "warn", "message": f"Stopped: {why}"})
    kept = len(checkpoint.get("results", [])) if checkpoint else 0
    await _push(job, {"type": "resumed", "ts": now, "cost": spent,
                      "message": f"Resumed: {kept} accepted questions kept" if checkpoint
                      else "Resumed: no saved questions from before, rewriting the same plan"})
    job.persist()
    job.task = asyncio.create_task(_run(job, checkpoint=checkpoint, spent=spent))
    return job.summary()


@app.post("/api/jobs/{jid}/resume")
async def resume_job(jid: str):
    """Resume a paused run, or pick up one that stopped part-way (see _restart)."""
    job = _job(jid)
    if job.status in RESUMABLE:
        return await _restart(job)
    if job.status != "paused" or not job.client:
        raise HTTPException(409, f"job is {job.status}")
    now = time.time()
    job.paused_total += now - (job.paused_at or now)
    job.status, job.paused_at = "running", None
    job.client.gate.set()
    await _push(job, {"type": "resumed", "ts": now, "cost": round(job.client.ledger.total, 5),
                      "message": f"Resumed (paused {job.paused_total:.0f}s in total)"})
    job.persist()
    return job.summary()


@app.post("/api/jobs/{jid}/stop")
async def stop_job(jid: str):
    """Cancel the job. Its log and cost stay in the job list; no paper is produced."""
    job = _job(jid)
    if job.status not in ACTIVE or not job.task:
        raise HTTPException(409, f"job is {job.status}")
    job.task.cancel()
    try:
        await asyncio.wait_for(asyncio.shield(job.task), timeout=10)
    except (asyncio.CancelledError, asyncio.TimeoutError):
        pass
    return job.summary()


@app.delete("/api/jobs/{jid}")
async def delete_job(jid: str):
    """Remove a finished job (and its log) from the list."""
    job = _job(jid)
    if job.status in ACTIVE:
        raise HTTPException(409, "stop the job first")
    JOBS.pop(jid, None)
    store.delete_job(jid)
    return {"ok": True}


@app.get("/api/jobs/{jid}")
async def job_status(jid: str):
    job = _job(jid)
    return {**job.summary(), "events": len(job.events) if job.events is not None else None}


@app.get("/api/jobs/{jid}/events")
async def job_events(jid: str):
    job = _job(jid)
    if job.events is None:  # a past job: its log is in the database
        job.events = store.job_events(jid)

    async def stream():
        i = 0
        while True:
            async with job.cond:
                while i >= len(job.events) and job.status in ACTIVE:
                    try:
                        await asyncio.wait_for(job.cond.wait(), timeout=15)
                    except asyncio.TimeoutError:
                        break
                batch = job.events[i:]
            if not batch and job.status in ACTIVE:
                yield {"event": "ping", "data": "{}"}
                continue
            for ev in batch:
                yield {"event": "message", "data": json.dumps(ev)}
            i += len(batch)
            if job.status not in ACTIVE and i >= len(job.events):
                return

    return EventSourceResponse(stream())


@app.get("/api/papers")
async def list_papers():
    return store.list_papers()


@app.get("/api/papers/{pid}")
async def get_paper(pid: str):
    paper = store.get_paper(pid)
    if not paper:
        raise HTTPException(404, "unknown paper")
    return {
        "id": paper.id, "title": paper.title, "level": paper.level, "seed": paper.seed,
        "created_at": paper.created_at, "cost_usd": paper.cost_usd, "stats": paper.stats,
        "files": {v: {"pdf": f"{v}.pdf", "docx": f"{v}.docx"} for v in VARIANTS},
        "brand": {"id": paper.brand.id, "name": paper.brand.name} if paper.brand else None,
        "rendering": pid in RENDERING,
        "rendered_at": paper.stats.get("rendered_at"),
        "render_error": paper.stats.get("render_error"),
        "questions": [
            {"number": q.number, "section": q.section, "topic": q.topic, "difficulty": q.difficulty, "bonus": q.bonus,
             "answer": q.answer_letter, "verified": q.verified, "source": q.source}
            for q in sorted(paper.questions, key=lambda q: q.number)
        ],
    }


@app.get("/api/papers/{pid}/preview/{variant}", response_class=HTMLResponse)
async def preview(pid: str, variant: str):
    if variant not in VARIANTS:
        raise HTTPException(404, "unknown variant")
    paper = store.get_paper(pid)
    if not paper:
        raise HTTPException(404, "unknown paper")
    return HTMLResponse(render_html(paper, variant, katex_base="/static/katex"))


@app.get("/api/papers/{pid}/files/{name}")
async def download(pid: str, name: str, inline: bool = False):
    if name not in ALLOWED_FILES or not pid.isalnum():
        raise HTTPException(404, "unknown file")
    path = config.OUTPUT_DIR / pid / name
    if not path.exists():
        raise HTTPException(404, "file not found")
    paper = store.get_paper(pid)
    stem = (paper.title if paper else pid).replace("/", "-").replace(" ", "_")
    return FileResponse(path, filename=f"{stem}_{name}", content_disposition_type="inline" if inline else "attachment")


# ------------------------------------------------------------------ institute brands
RENDERING: set[str] = set()  # papers being re-rendered with a new brand


@app.get("/api/brand-templates")
async def brand_templates():
    return branding.catalogue()


@app.get("/api/brands")
async def list_brands():
    """Saved brands without their logo bytes (the list only needs names)."""
    return [{**b.model_dump(exclude={"logo"}), "has_logo": bool(b.logo)} for b in store.list_brands()]


def _brand(bid: str) -> Brand:
    b = store.get_brand(bid)
    if not b:
        raise HTTPException(404, "unknown brand")
    return b


@app.get("/api/brands/{bid}")
async def get_brand(bid: str):
    return _brand(bid)


def _stamp(brand: Brand, bid: str) -> Brand:
    return brand.model_copy(update={"id": bid, "updated_at": datetime.now(timezone.utc).isoformat()})


@app.post("/api/brands")
async def create_brand(brand: Brand):
    b = _stamp(brand, secrets.token_hex(5))
    store.save_brand(b)
    return b


@app.put("/api/brands/{bid}")
async def update_brand(bid: str, brand: Brand):
    _brand(bid)
    b = _stamp(brand, bid)
    store.save_brand(b)
    return b


@app.delete("/api/brands/{bid}")
async def delete_brand(bid: str):
    if not store.delete_brand(bid):
        raise HTTPException(404, "unknown brand")
    return {"ok": True}


@app.post("/api/brands/preview.pdf")
async def brand_preview(brand: Brand):
    """A two-page sample paper typeset with an (unsaved) brand."""
    pdf = await render_sample_pdf(brand)
    return Response(pdf, media_type="application/pdf", headers={"Cache-Control": "no-store"})


class RebrandRequest(BaseModel):
    brand_id: str | None = None


async def _rerender(pid: str) -> None:
    try:
        paper = store.get_paper(pid)
        await render_all(paper, config.OUTPUT_DIR / pid)
        paper.stats.pop("render_error", None)
    except Exception as e:  # keep the error for the paper page
        traceback.print_exc()
        paper = store.get_paper(pid)
        paper.stats["render_error"] = f"{type(e).__name__}: {e}"
    finally:
        RENDERING.discard(pid)
    paper.stats["rendered_at"] = time.time()
    store.save_paper(paper)


@app.post("/api/papers/{pid}/brand", status_code=202)
async def rebrand(pid: str, req: RebrandRequest):
    """Re-typeset a finished paper's PDF and Word files with another brand (or none). No model calls."""
    paper = store.get_paper(pid)
    if not paper:
        raise HTTPException(404, "unknown paper")
    if pid in RENDERING:
        raise HTTPException(409, "this paper is already being re-rendered")
    paper.brand = _brand(req.brand_id) if req.brand_id else None
    store.save_paper(paper)
    RENDERING.add(pid)
    asyncio.create_task(_rerender(pid))
    return {"ok": True, "rendering": True}
