"""Generate a paper from the terminal.

If the web app is running (default http://127.0.0.1:8000) the job is submitted to it, so its progress shows live
in the browser as well as here. With no server (or --local) the pipeline runs in this process.

    python backend/scripts/generate.py --level reference
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402

SERVER = os.getenv("BITSATGEN_SERVER", "http://127.0.0.1:8000")


def show(ev: dict, t0: float) -> None:
    kind = ev.get("type")
    stamp = f"[{time.time() - t0:6.1f}s ${ev.get('cost', 0):.4f}]"
    if kind in ("stage", "log", "error", "render"):
        who = ev.get("agent") or ev.get("stage") or kind
        print(f"{stamp} {who}: {ev.get('message')}", flush=True)
    elif kind == "counters":
        print(f"{stamp} progress: {ev['accepted']}/{ev['total']} accepted · verified {ev['verifier_passes']} · "
              f"rejected critic {ev['critic_rejections']} / verifier {ev['verifier_rejections']} · "
              f"arbitrated {ev['arbitrations']} · flagged {ev['flagged']}", flush=True)


def summarize(stats: dict, cost: float, where: str, t0: float) -> None:
    print(json.dumps({k: v for k, v in stats.items() if k != "llm"}, indent=1))
    print("LLM:", json.dumps(stats.get("llm", {}), indent=1))
    print(f"cost ${cost:.4f} in {time.time() - t0:.0f}s -> {where}")


def via_server(args) -> bool:
    try:
        httpx.get(f"{SERVER}/api/config", timeout=3).raise_for_status()
    except httpx.HTTPError:
        return False
    body = {"level": args.level, "title": args.title, "seed": args.seed}
    r = httpx.post(f"{SERVER}/api/papers", params={"source": "cli"}, json=body, timeout=10)
    if r.status_code >= 400:
        sys.exit(f"server refused: {r.text}")
    jid = r.json()["job_id"]
    print(f"submitted job {jid} to {SERVER} (watch it live in the browser)", flush=True)
    t0 = time.time()
    last_counters = 0.0
    with httpx.stream("GET", f"{SERVER}/api/jobs/{jid}/events", timeout=None) as resp:
        for line in resp.iter_lines():
            if not line.startswith("data:"):
                continue
            ev = json.loads(line[5:].strip() or "{}")
            if ev.get("type") == "counters":  # throttle the chatty counter stream in the terminal
                if time.time() - last_counters < 5:
                    continue
                last_counters = time.time()
            show(ev, t0)
            if ev.get("type") == "done":
                summarize(ev.get("stats", {}), ev.get("cost", 0), config.OUTPUT_DIR / ev["paper_id"], t0)
                return True
            if ev.get("type") == "error":
                sys.exit(1)
            if ev.get("type") == "cancelled":
                sys.exit(130)
    return True


async def local(args) -> None:
    from app.agents.orchestrator import Orchestrator
    from app.models import GenerationRequest
    from app.render import render_all
    from app.store import Store

    print("no server running: generating in this process (progress will not appear in the web app)", flush=True)
    store = Store()
    t0 = time.time()
    pid = secrets.token_hex(6)
    orch = Orchestrator(store, lambda ev: show(ev, t0))
    paper = await orch.run(GenerationRequest(level=args.level, title=args.title, seed=args.seed), pid)
    store.save_paper(paper)
    res = await render_all(paper, config.OUTPUT_DIR / pid, emit=lambda ev: show(ev, t0))
    paper.stats["katex_errors"] = res["katex_errors"]
    store.save_paper(paper)
    summarize(paper.stats, paper.cost_usd, config.OUTPUT_DIR / pid, t0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", default="reference", choices=["reference", "harder", "hardest"])
    ap.add_argument("--title", default=None)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--local", action="store_true", help="run in this process even if the server is up")
    a = ap.parse_args()
    if a.local or not via_server(a):
        asyncio.run(local(a))
