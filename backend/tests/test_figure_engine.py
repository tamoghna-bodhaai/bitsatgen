"""Figure engine: brief -> RDKit (chem) or coder -> sandboxed run -> vision checker -> retry."""
from __future__ import annotations

import asyncio
import io
import random

import cairosvg
from PIL import Image

from app.agents.writer import SectionWriterAgent
from app.figures import chem_scheme
from app.figures.engine import FigureAgent, png_to_svg
from app.figures.runner import run_python
from app.llm.openrouter import CostLedger, LLMError
from app.models import FigureSpec, SlotSpec

GOOD_CODE = "fig, ax = plt.subplots(figsize=(2, 1.5))\nax.plot([0, 1], [0, 1], 'k')\nax.set_xlabel('x')\nplt.savefig('fig.png')"
BAD_CODE = "raise ValueError('boom')"


class ScriptedClient:
    """Returns queued replies per agent and records every user message it was sent."""

    def __init__(self, **replies):
        self.ledger = CostLedger()
        self.replies = {k: list(v) for k, v in replies.items()}
        self.sent: dict[str, list] = {}

    async def chat_json(self, *, agent, model, system, user, **kw):
        self.ledger.add(agent, {"cost": 0.001})
        self.sent.setdefault(agent, []).append(user)
        r = self.replies[agent].pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _draw(client, spec, stem="Find the slope of the line shown in the figure.", **kw):
    return asyncio.run(FigureAgent(client).draw(spec, stem, **kw))


def _ink(svg: str) -> bool:
    """The SVG wrapper rasterises (as the DOCX renderer does) to something that is not blank."""
    png = cairosvg.svg2png(bytestring=svg.encode(), background_color="white")
    im = Image.open(io.BytesIO(png)).convert("L")
    return im.getextrema()[0] < 128


PLOT = FigureSpec(kind="plot", description="A straight line y = x through the origin, axes labelled x and y.")


def test_runner_collects_output_and_errors():
    ok = run_python(GOOD_CODE, want=("fig.png",))
    assert ok.ok and ok.files["fig.png"][:8] == b"\x89PNG\r\n\x1a\n"
    bad = run_python(BAD_CODE, want=("fig.png",))
    assert not bad.ok and "boom" in bad.stderr and "not written" in bad.stderr


def test_code_figure_checked_ok():
    client = ScriptedClient(figure_coder=[{"code": GOOD_CODE, "width_pct": 50}],
                            figure_checker=[{"ok": True, "problems": []}])
    r = _draw(client, PLOT)
    assert r.ok and not r.problems and r.width_pct == 50
    assert 'width="160.0"' in r.svg and "data:image/png;base64," in r.svg and _ink(r.svg)
    img = client.sent["figure_checker"][0][1]
    assert img["type"] == "image_url" and img["image_url"]["url"].startswith("data:image/png;base64,")


def test_script_failure_and_checker_rejection_feed_back_to_coder():
    client = ScriptedClient(
        figure_coder=[{"code": BAD_CODE, "width_pct": 50}, {"code": GOOD_CODE, "width_pct": 50},
                      {"code": GOOD_CODE, "width_pct": 55}],
        figure_checker=[{"ok": False, "problems": ["label y is missing"]}, {"ok": True, "problems": []}])
    r = _draw(client, PLOT)
    assert r.ok and r.width_pct == 55
    second, third = client.sent["figure_coder"][1], client.sent["figure_coder"][2]
    assert "The script failed" in second and "boom" in second and BAD_CODE in second
    assert "label y is missing" in third


def test_best_effort_kept_with_problems_after_max_tries():
    client = ScriptedClient(figure_coder=[{"code": GOOD_CODE, "width_pct": 50}] * 2,
                            figure_checker=[{"ok": False, "problems": ["arrow missing"]}] * 2)
    r = _draw(client, PLOT, max_tries=2)
    assert not r.ok and r.svg and r.problems == ["arrow missing"]


def test_nothing_drawable_returns_no_svg():
    client = ScriptedClient(figure_coder=[LLMError("bad json"), {"code": BAD_CODE}])
    r = _draw(client, PLOT, max_tries=2)
    assert not r.ok and r.svg is None


def test_unreadable_checker_is_asked_twice_then_marked_unchecked():
    client = ScriptedClient(figure_coder=[{"code": GOOD_CODE, "width_pct": 50}],
                            figure_checker=[{"verdict": "fine"}, LLMError("no vision")])
    r = _draw(client, PLOT)
    assert r.ok and r.svg and r.problems == ["figure not checked: checker reply unreadable"]
    assert len(client.sent["figure_checker"]) == 2


def test_check_disabled_skips_checker():
    client = ScriptedClient(figure_coder=[{"code": GOOD_CODE, "width_pct": 40}])
    r = _draw(client, PLOT, check=False)
    assert r.ok and "figure_checker" not in client.sent


def test_chem_labelled_set_and_reaction_are_drawn_without_llm():
    client = ScriptedClient()
    spec = FigureSpec(kind="chem", smiles="Oc1ccccc1.Cc1ccccc1.c1ccccc1",
                      description="Three structures side by side: label the first structure I, the second II, the third III.")
    r = _draw(client, spec, stem="Arrange I, II and III in increasing order of reactivity.")
    assert r.ok and not r.problems and _ink(r.svg)
    assert chem_scheme.parse_labels(spec.description, 3, "Arrange I, II and III") == ["I", "II", "III"]
    rxn = FigureSpec(kind="chem", smiles="c1ccccc1>>c1ccccc1[N+](=O)[O-]",
                     description='Benzene converted to nitrobenzene with "conc. HNO3, conc. H2SO4" written above the arrow.')
    r2 = _draw(client, rxn, stem="Identify the product.")
    assert r2.ok and _ink(r2.svg)
    assert client.ledger.calls == 0


def test_invalid_chem_smiles_falls_back_to_coder():
    client = ScriptedClient(figure_coder=[{"code": GOOD_CODE, "width_pct": 45}],
                            figure_checker=[{"ok": True, "problems": []}])
    r = _draw(client, FigureSpec(kind="chem", smiles="not-a-smiles(", description="Benzene ring with an OH group at C1."))
    assert r.ok and "SMILES hint: not-a-smiles(" in client.sent["figure_coder"][0]


def test_png_wrapper_scales_with_width_pct():
    png = run_python(GOOD_CODE, want=("fig.png",)).files["fig.png"]
    assert 'width="96.0"' in png_to_svg(png, 30) and 'width="288.0"' in png_to_svg(png, 90)


def test_writer_turns_figure_brief_into_spec():
    w = SectionWriterAgent(client=None, section="physics", level="reference", rng=random.Random(0))
    slot = SlotSpec(number=7, section="physics", topic="Current electricity", qtype="figure_based", difficulty="medium")
    base = {"number": 7, "stem": "Find the current through the 4 ohm resistor in the circuit shown in the figure.",
            "options": ["1 A", "2 A", "3 A", "4 A"], "answer": "B", "solution": "By KVL, $I = 2$ A."}
    q = w._to_question(slot, {**base, "figure": {"kind": "circuit", "smiles": "CCO",
                                                 "description": "A 12 V battery in series with a 2 ohm and a 4 ohm resistor."}})
    assert q.figure_spec.kind == "circuit" and q.figure_spec.smiles is None and q.figure_svg is None
    assert q.verifier_note.startswith("figure: A 12 V battery")
    assert "without a figure brief" in w._to_question(slot, {**base, "figure": None})
    assert "too short" in w._to_question(slot, {**base, "figure": {"kind": "plot", "description": "a line"}})
