"""Offline fixture: a full 142-question paper (planner + real figure generators + sample text questions)."""
from __future__ import annotations

import random

from app.agents.assembler import assemble
from app.agents.orchestrator import Orchestrator
from app.agents.planner import plan
from app.models import Paper, Question

SAMPLES = {
    "physics": dict(
        stem="A stone is thrown vertically upward. It passes point $A$ with speed $v$ and point $B$, $3\\,\\text{m}$ higher, "
        "with speed $\\frac{v}{2}$. The maximum height reached above $B$ is:",
        options=["1 m", "2 m", "3 m", "5 m"], answer=0,
        solution="$\\left(\\frac{v}{2}\\right)^2 = v^2 - 2g(3) \\Rightarrow v^2 = 8g$\n\n$h = \\frac{(v/2)^2}{2g} = \\frac{8g}{8g} = 1\\,\\text{m}$",
    ),
    "chemistry": dict(
        stem="Match List-I with List-II.\n\n| List-I (Reaction) | List-II (Reagent) |\n|---|---|\n| A. Rosenmund reduction | I. $\\text{Zn-Hg/HCl}$ |\n"
        "| B. Clemmensen reduction | II. $\\text{H}_2/\\text{Pd-BaSO}_4$ |\n| C. Reimer–Tiemann | III. $\\text{CHCl}_3/\\text{NaOH}$ |\n"
        "| D. Etard reaction | IV. $\\text{CrO}_2\\text{Cl}_2$ |\n\nThe product of the Etard reaction on toluene is [[smiles:O=Cc1ccccc1]].",
        options=["A-II, B-I, C-III, D-IV", "A-I, B-II, C-III, D-IV", "A-II, B-I, C-IV, D-III", "A-III, B-I, C-II, D-IV"],
        answer=0, solution="Rosenmund: $\\text{H}_2/\\text{Pd-BaSO}_4$; Clemmensen: Zn-Hg/HCl; Reimer–Tiemann: $\\text{CHCl}_3$/NaOH; Etard: $\\text{CrO}_2\\text{Cl}_2$.",
    ),
    "mathematics": dict(
        stem="The value of $\\displaystyle\\int_{0}^{\\pi/2} \\frac{\\sin x}{\\sin x + \\cos x}\\,dx$ is",
        options=["$\\frac{\\pi}{4}$", "$\\frac{\\pi}{2}$", "$\\pi$", "$0$"], answer=0,
        solution="Using $\\int_0^a f(x)dx = \\int_0^a f(a-x)dx$, $2I = \\int_0^{\\pi/2} dx = \\frac{\\pi}{2}$, so $I = \\frac{\\pi}{4}$.",
    ),
    "english": dict(
        stem="Choose the word opposite in meaning to the word given in capital.\n\n**OBDURATE**",
        options=["Stubborn", "Yielding", "Callous", "Rigid"], answer=1,
        solution="Obdurate means stubbornly refusing to change; the opposite is yielding.",
    ),
    "reasoning": dict(
        stem="Pointing to a woman, Nirmal said, \"She is the daughter of my wife's grandfather's only child.\" How is the woman related to Nirmal?",
        options=["Sister-in-law", "Wife", "Daughter", "Cousin"], answer=0,
        solution="Wife's grandfather's only child is wife's parent; the parent's daughter is the wife or her sister, i.e. sister-in-law.",
    ),
}


def fixture_paper(seed: int = 7, level: str = "reference") -> Paper:
    rng = random.Random(seed)
    slots = plan(level, seed)
    orch = Orchestrator.__new__(Orchestrator)
    qs: dict[int, Question] = {}
    for s in slots:
        if s.generator:
            qs[s.number] = Orchestrator._figure_question(orch, s, rng.randrange(2**31), set())
        else:
            d = SAMPLES[s.section]
            qs[s.number] = Question(number=s.number, section=s.section, topic=s.topic, qtype=s.qtype,
                                    difficulty=s.difficulty, bonus=s.bonus, verified=True, **d)
    ordered, stats = assemble(qs, rng)
    return Paper(id="fixture", title="BITSAT Practice Paper – Set FIXTURE", level=level, seed=seed,
                 questions=ordered, stats=stats)
