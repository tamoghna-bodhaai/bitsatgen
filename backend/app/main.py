"""FastAPI app: start generations, stream agent progress over SSE, serve previews and downloads."""
from __future__ import annotations

import asyncio
import json
import secrets
import time
import traceback
from dataclasses import dataclass, field

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from . import config
from .agents.orchestrator import Orchestrator
from .llm.openrouter import CostLedger, OpenRouterClient
from .models import GenerationRequest
from .render import render_all
from .render.html import VARIANTS, render_html
from .store import Store

app = FastAPI(title="BITSAT Paper Generator")
store = Store()
app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")

ALLOWED_FILES = {f"{v}.{ext}" for v in VARIANTS for ext in ("pdf", "docx")} | {"paper.json"}


ACTIVE = ("running", "paused")  # a job in one of these states has a live task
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
                  started_at=summ.get("started_at", 0), finished_at=summ.get("finished_at"))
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


async def _run(job: Job) -> None:
    ledger = CostLedger()
    client = None
    try:
        client = job.client = OpenRouterClient(ledger)
        orch = Orchestrator(store, emit=lambda ev: _push(job, ev), client=client)
        paper = await orch.run(job.request, job.id)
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
        await _finish(job, "done", {"type": "done", "paper_id": paper.id, "cost": paper.cost_usd, "stats": paper.stats,
                                    "files": result["files"], "message": "Paper ready"})
    except asyncio.CancelledError:
        await _finish(job, "cancelled", {"type": "cancelled", "level": "error", "cost": round(ledger.total, 5),
                                         "message": f"Stopped by user (spent ${ledger.total:.4f})"})
    except Exception as e:  # report every failure to the UI
        job.error = f"{type(e).__name__}: {e}"
        traceback.print_exc()
        await _finish(job, "error", {"type": "error", "message": job.error, "cost": round(ledger.total, 5)})
    finally:
        job.client = None
        if client:
            await client.aclose()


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


@app.post("/api/jobs/{jid}/resume")
async def resume_job(jid: str):
    job = _job(jid)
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

