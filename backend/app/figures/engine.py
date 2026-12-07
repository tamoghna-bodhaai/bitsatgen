"""Figure engine: the writer's FigureSpec (drawing brief) -> stem figure.

Same logic as the bitqgen figure agent:
  chem  -> deterministic RDKit drawing from SMILES (labelled structure sets, reaction schemes with their conditions,
           self-checked); anything RDKit cannot draw falls through to code.
  other -> figure_coder writes matplotlib / schemdraw code -> isolated run -> figure_checker (vision) compares the
           rendered PNG with the brief -> retry with the error / reviewer notes.

The PNG is wrapped in a small SVG document so it travels in `Question.figure_svg` like every other figure: the HTML,
PDF and DOCX renderers need no changes.
"""
from __future__ import annotations

import asyncio
import base64
import io
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from .. import config
from ..llm.openrouter import BudgetExceeded, LLMError, OpenRouterClient
from ..models import FigureSpec
from . import chem_scheme
from .runner import run_python

DEFAULT_W = {"circuit": 60, "plot": 50, "diagram": 55, "chem": 45}
COLUMN_PX = 320  # one column of the two-column A4 paper in CSS px (the HTML renderer caps stem figures here)


@dataclass
class FigureResult:
    ok: bool
    svg: str | None = None  # set whenever something was drawn, even with problems (best effort)
    width_pct: int = 50
    problems: list[str] = field(default_factory=list)
    code: str = ""
    cost: float = 0.0


def png_to_svg(png: bytes, width_pct: int) -> str:
    """Wrap a PNG in an SVG whose displayed width is `width_pct` of one paper column."""
    w, h = Image.open(io.BytesIO(png)).size
    dw = max(40.0, COLUMN_PX * width_pct / 100)
    dh = dw * h / w
    b64 = base64.b64encode(png).decode()
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{dw:.1f}" height="{dh:.1f}" viewBox="0 0 {w} {h}">'
        f'<image width="{w}" height="{h}" xlink:href="data:image/png;base64,{b64}"/></svg>'
    )


def _image_part(png: bytes) -> dict:
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}


def _as_bool(v) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("true", "false"):
        return v.strip().lower() == "true"
    return None


class FigureAgent:
    name = "figure"

    def __init__(self, client: OpenRouterClient, max_concurrent_runs: int = 4):
        self.client = client
        self._runs = asyncio.Semaphore(max_concurrent_runs)

    async def draw(self, spec: FigureSpec, stem: str, *, check: bool | None = None,
                   max_tries: int | None = None) -> FigureResult:
        check = config.CHECK_FIGURES if check is None else check
        max_tries = max_tries or config.FIGURE_MAX_TRIES
        start = self.client.ledger.total
        res = FigureResult(ok=False)
        try:
            if spec.kind == "chem" and spec.smiles and chem_scheme.valid_smiles(spec.smiles):
                chem = await asyncio.to_thread(self._chem, spec, stem)
                if isinstance(chem, FigureResult):
                    return chem
                res.problems.append(chem)
            await self._code_loop(spec, stem, res, check, max_tries)
        except BudgetExceeded as e:  # keep any render made so far, reported with the reason it is unchecked
            res.ok = False
            res.problems.append(str(e))
        res.cost = self.client.ledger.total - start
        return res

    # ---------------------------------------------------------------- chem: RDKit, no LLM
    @staticmethod
    def _chem(spec: FigureSpec, stem: str) -> FigureResult | str:
        """Deterministic drawing; returns the result, or a problem string when RDKit could not draw it."""
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "fig.png"
            try:
                cf = chem_scheme.draw_for_question(spec.smiles, out, brief=spec.description or "", stem=stem)
            except Exception as e:  # noqa: BLE001
                return f"RDKit could not draw {spec.smiles!r}: {e}"
            width = chem_scheme.natural_width(out)
            return FigureResult(ok=not cf.problems, svg=png_to_svg(out.read_bytes(), width), width_pct=width,
                                problems=cf.problems)

    # ---------------------------------------------------------------- coder -> run -> checker loop
    async def _code_loop(self, spec: FigureSpec, stem: str, res: FigureResult, check: bool, max_tries: int) -> None:
        from ..agents.prompts import FIGURE_CODER_SYSTEM, figure_coder_user

        feedback, prev_code = "", ""
        for _ in range(max_tries):
            try:
                data = await self.client.chat_json(
                    agent="figure_coder", model=config.FIGURE_CODER_MODEL, system=FIGURE_CODER_SYSTEM,
                    user=figure_coder_user(stem, spec.kind, spec.description, spec.smiles, prev_code, feedback),
                    max_tokens=8000, temperature=0.3, reasoning_effort=config.FIGURE_CODER_REASONING_EFFORT,
                )
            except LLMError as e:
                feedback = f"Reply was not valid JSON ({e})."
                continue
            code = data.get("code")
            if not isinstance(code, str) or not code.strip():
                feedback = 'Reply had no "code" string.'
                continue
            prev_code = code
            async with self._runs:
                run = await asyncio.to_thread(run_python, code, want=("fig.png",),
                                              timeout=config.FIGURE_RUN_TIMEOUT_S)
            if not run.ok:
                feedback = "The script failed:\n" + run.stderr[-2500:]
                continue
            png = run.files["fig.png"]
            try:
                width = int(data.get("width_pct") or DEFAULT_W.get(spec.kind, 50))
            except (TypeError, ValueError):
                width = DEFAULT_W.get(spec.kind, 50)
            res.width_pct = max(20, min(95, width))
            try:
                res.svg = png_to_svg(png, res.width_pct)
            except Exception as e:  # noqa: BLE001  (not a readable PNG)
                res.svg = None
                feedback = f"fig.png is not a readable PNG image ({e})."
                continue
            res.code = code
            if not check:
                res.ok, res.problems = True, []
                return
            verdict = await self._check(spec, stem, png)
            if verdict is None:  # an unreadable reply used to count as a pass: ask once more
                verdict = await self._check(spec, stem, png)
            if verdict is None:
                res.ok = True  # keep the drawing, but say it was never checked
                res.problems = ["figure not checked: checker reply unreadable"]
                return
            ok, problems = verdict
            if ok:
                res.ok, res.problems = True, []
                return
            res.ok = False
            res.problems = problems or ["the checker rejected the figure without naming a defect"]
            feedback = "A reviewer looked at the rendered image and found:\n- " + "\n- ".join(res.problems)
        # best effort: res.svg may hold the last render, with its problems listed

    async def _check(self, spec: FigureSpec, stem: str, png: bytes) -> tuple[bool, list[str]] | None:
        from ..agents.prompts import FIGURE_CHECKER_SYSTEM

        content = [{"type": "text", "text": f"Question:\n{stem}\n\nDrawing brief:\n{spec.description}"},
                   _image_part(png)]
        try:
            data = await self.client.chat_json(
                agent="figure_checker", model=config.FIGURE_CHECKER_MODEL, system=FIGURE_CHECKER_SYSTEM,
                user=content, max_tokens=2000, temperature=0.0, reasoning_effort="low", retries=1,
            )
        except LLMError:
            return None
        ok = _as_bool(data.get("ok"))
        if ok is None:
            return None
        probs = data.get("problems") or []
        if not isinstance(probs, list):
            probs = [str(probs)]
        return ok, [str(p).strip() for p in probs if str(p).strip()]
