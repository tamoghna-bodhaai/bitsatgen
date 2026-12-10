"""Offline tests: generators, planner, full orchestrator run with a fake LLM, assembler and renderers."""
from __future__ import annotations

import asyncio
import json
import random
import re
import zipfile
from collections import Counter

import pytest

from app import config
from app.agents.assembler import assemble, shufflable
from app.agents.orchestrator import Orchestrator
from app.agents.planner import plan
from app.figures.lr_counting import count_triangles
from app.figures.lr_cube_dice import NETS, net_opposites
from app.figures.registry import GENERATORS, generate
from app.llm.openrouter import CostLedger, parse_json
from app.models import GenerationRequest
from app.store import Store


# ------------------------------------------------------------------ figure generators
@pytest.mark.parametrize("name", list(GENERATORS))
def test_generators_produce_four_distinct_options(name):
    for seed in range(40):
        for d in ("easy", "medium", "hard"):
            it = generate(name, seed, d)
            assert 0 <= it.answer < 4
            if it.option_svgs:
                assert len(set(it.option_svgs)) == 4
            else:
                assert len(set(it.options)) == 4


def test_triangle_counter_known_figures():
    square = [((0, 0), (1, 0)), ((1, 0), (1, 1)), ((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0), (1, 1)), ((1, 0), (0, 1))]
    assert count_triangles(square) == 8
    tri = [((0.5, 0), (0, 1)), ((0.5, 0), (1, 1)), ((0, 1), (1, 1)), ((0.5, 0), (0.3, 1)), ((0.5, 0), (0.7, 1))]
    assert count_triangles(tri) == 6


def test_cube_nets_fold_into_three_opposite_pairs():
    for net in NETS:
        opp = net_opposites(net)
        assert all(opp[opp[c]] == c and opp[c] != c for c in net)
    # standard cross: the two cells either side of the centre are opposite
    assert net_opposites(NETS[0])[(1, 0)] == (1, 2)


# ------------------------------------------------------------------ planner
@pytest.mark.parametrize("level", ["reference", "harder", "hardest"])
def test_plan_matches_bitsat_pattern(level):
    slots = plan(level, 123)
    assert [s.number for s in slots] == list(range(1, 143))
    ranges = {"physics": (1, 30), "chemistry": (31, 60), "english": (61, 70), "reasoning": (71, 90), "mathematics": (91, 130)}
    for s in slots[:130]:
        lo, hi = ranges[s.section]
        assert lo <= s.number <= hi and not s.bonus
    assert Counter(s.section for s in slots[130:]) == {"physics": 4, "chemistry": 4, "mathematics": 4}
    from app.figures.registry import PICTURE_GENERATORS

    assert 4 <= sum(1 for s in slots if s.generator in PICTURE_GENERATORS) <= 5  # real 2025/26 papers: 4-5 pictures
    lr = [s for s in slots if s.section == "reasoning"]
    assert 11 <= sum(1 for s in lr if s.generator and s.generator not in PICTURE_GENERATORS) <= 15


def test_harder_levels_shift_difficulty():
    def hard_share(level):
        s = [x for x in plan(level, 5) if x.section in ("physics", "chemistry", "mathematics")]
        return sum(x.difficulty == "hard" for x in s) / len(s)

    assert hard_share("reference") < hard_share("harder") < hard_share("hardest")


def test_parse_json_tolerates_fences_and_single_backslashes():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Here: {"s": "$\\frac{1}{2}$"}')["s"] == "$\\frac{1}{2}$"


# ------------------------------------------------------------------ fake LLM pipeline
class FakeClient:
    """Mimics OpenRouterClient: writer returns templated questions, verifier disagrees on chosen slots once."""

    def __init__(self, disagree_once: set[int]):
        self.ledger = CostLedger()
        self.disagree_once = set(disagree_once)
        self.calls = Counter()

    async def chat_json(self, *, agent, model, system, user, **kw):
        self.ledger.add(agent, {"cost": 0.0004, "prompt_tokens": 1000, "completion_tokens": 500})
        self.calls[agent] += 1
        if agent.startswith("writer"):
            nums = [int(n) for n in re.findall(r"^#(\d+) \|", user, re.M)]
            qs = []
            for n in nums:
                group = re.search(rf"^#{n} \|.*passage group: (\w+)", user, re.M)
                reaction = re.search(rf"^#{n} \|.*qtype: reaction_identify", user, re.M)
                match = re.search(rf"^#{n} \|.*qtype: match_list", user, re.M)
                qs.append({
                    "number": n,
                    "stem": f"Original question {n} {random.random():.6f}: compute the value of $x^{{{n}}}$ when x = 1 for "
                            f"case {n} with distinct wording {n * 7919}."
                            + (" Reactant $\\xrightarrow{\\text{reagent}}$ X; identify X." if reaction else "")
                            + ("\n\n| List-I | List-II |\n|---|---|\n| A | I |\n| B | II |\n| C | III |\n| D | IV |"
                               if match else ""),
                    "passage": "A shared passage about attention." if group else None,
                    "options": [f"${n}$", f"${n + 1}$", f"${n + 2}$", f"${n + 3}$"],
                    "answer": "A",
                    "solution": f"Direct substitution gives ${n}$.",
                    "figure": {"kind": "plot", "description": f"Straight line y = x from (0, 0) to ({n}, {n}), axes labelled x and y.",
                               "smiles": None} if "figure_based" in user else None,
                })
            return {"questions": qs}
        if agent == "figure_coder":
            return {"code": "fig, ax = plt.subplots(figsize=(2, 1.5))\nax.plot([0, 1], [0, 1], 'k')\nplt.savefig('fig.png')",
                    "width_pct": 45}
        if agent == "figure_checker":
            assert isinstance(user, list) and user[1]["image_url"]["url"].startswith("data:image/png;base64,")
            return {"ok": True, "problems": []}
        # verifier
        n = int(re.search(r"Original question (\d+)", user).group(1))
        if n in self.disagree_once:
            self.disagree_once.discard(n)
            return {"answer": "B", "confidence": 0.9, "working": "computed differently"}
        return {"answer": "A", "confidence": 0.95, "working": "ok"}

    async def aclose(self):
        pass


@pytest.fixture()
def tmp_store(tmp_path):
    return Store(tmp_path / "t.db")


def test_orchestrator_full_run_with_regeneration(tmp_store):
    events = []
    client = FakeClient(disagree_once={5, 40, 100})
    orch = Orchestrator(tmp_store, emit=events.append, client=client)
    paper = asyncio.run(orch.run(GenerationRequest(level="reference", seed=11), "testpaper"))
    assert [q.number for q in paper.questions] == list(range(1, 143))
    assert paper.stats["verifier_rejections"] == 3
    # a disputed key goes straight to the arbiter; when it upholds the key nothing is rewritten
    assert paper.stats["arbitrations"] == 3 and paper.stats["regenerations"] == 0
    assert paper.stats["rejection_reasons"]["solver disagreed"] == 3
    llm = [q for q in paper.questions if q.source == "llm"]
    assert all(q.verified for q in llm)
    assert paper.cost_usd < config.BUDGET_HARD_CAP
    dist = paper.stats["answer_distribution"]
    assert max(dist.values()) - min(dist.values()) <= 6, dist  # balanced key
    # every answer still points at the option the writer marked correct (writer always wrote option "$n$")
    for q in llm:
        if shufflable(q):
            assert q.options[q.answer] == f"${q.number}$"
    assert any(e["type"] == "progress" for e in events)
    # figure_based questions: the writer gave a brief, the engine drew it after verification
    figs = [q for q in llm if q.figure_spec is not None]
    assert figs and all(q.figure_svg and "data:image/png;base64," in q.figure_svg for q in figs)
    assert paper.stats["figures_drawn"] == len(figs) and paper.stats["figure_failures"] == 0
    assert client.calls["figure_coder"] == len(figs) and client.calls["figure_checker"] == len(figs)


def test_duplicate_of_reference_is_rejected(tmp_store):
    from app.agents.critic import CriticAgent
    from app.models import Question

    rows = [json.loads(x) for x in config.EXEMPLARS_PATH.read_text().splitlines()]
    ref = next(r for r in rows if r["section"] == "physics" and len(r["stem"].split()) > 30)
    q = Question(number=1, section=ref["section"], topic="t", qtype="numerical_mcq", difficulty="easy",
                 stem=ref["stem"], options=["1", "2", "3", "4"], answer=0, solution="because so")
    problems = CriticAgent(tmp_store, "p").review(q)
    assert any("similar" in p for p in problems)


# ------------------------------------------------------------------ assembler
def test_answer_balancing_keeps_correct_option():
    from tests.fixtures import fixture_paper

    paper = fixture_paper(seed=3)
    qs = {q.number: q for q in paper.questions}
    correct_text = {n: (q.option_svgs or q.options)[q.answer] for n, q in qs.items()}
    ordered, stats = assemble(qs, random.Random(9))
    for q in ordered:
        assert (q.option_svgs or q.options)[q.answer] == correct_text[q.number]


# ------------------------------------------------------------------ renderers
def test_render_all_variants(tmp_path):
    from app.render import render_all
    from tests.fixtures import fixture_paper

    paper = fixture_paper(seed=4)
    res = asyncio.run(render_all(paper, tmp_path))
    assert all(v == 0 for v in res["katex_errors"].values()), res["katex_errors"]
    for v in ("question_paper", "answer_key", "solutions"):
        assert (tmp_path / f"{v}.pdf").read_bytes()[:4] == b"%PDF"
        with zipfile.ZipFile(tmp_path / f"{v}.docx") as z:
            xml = z.read("word/document.xml").decode()
        if v != "answer_key":
            assert 'w:num="2"' in xml and "<m:oMath" in xml


# ------------------------------------------------------------------ regressions from the 2026-12-06 quality review
def test_shuffle_remaps_letters_in_solution():
    from app.agents.assembler import _permute
    from app.models import Question

    q = Question(number=84, section="reasoning", topic="t", qtype="odd_figure", difficulty="easy",
                 stem="Select the figure that is different.", options=["", "", "", ""],
                 option_svgs=["<svg a/>", "<svg b/>", "<svg c/>", "<svg d/>"], answer=3,
                 solution="Figure (D) is the mirror image, so option (D) is different.", source="generator")
    for new in range(4):
        _permute(q, new, random.Random(new))
        letter = "ABCD"[q.answer]
        assert q.solution == f"Figure ({letter}) is the mirror image, so option ({letter}) is different."
        assert q.option_svgs[q.answer] == "<svg d/>"


def test_no_improvement_and_no_error_stay_in_place():
    from app.models import Question

    q = Question(number=63, section="english", topic="g", qtype="sentence_improvement", difficulty="easy",
                 stem="Hardly had we arrived <u>than it rained</u>.", options=["when it rained", "then it rained",
                 "that it rained", "No improvement"], answer=0, solution="Hardly ... when.")
    assert not shufflable(q)


def _q(**kw):
    from app.models import Question

    base = dict(number=1, section="mathematics", topic="t", qtype="numerical_mcq", difficulty="easy",
                stem="Find the value of the given expression for the stated case.", options=["1", "2", "3", "4"],
                answer=0, solution="It equals $1$ by direct computation.")
    base.update(kw)
    return Question(**base)


def test_critic_catches_review_defects(tmp_store):
    from app.agents.critic import CriticAgent

    c = CriticAgent(tmp_store, "p")
    same = c.review(_q(options=[r"$\frac{1}{2}$", r"$\frac{20}{35}$", r"$\frac{20}{39}$", r"$\frac{4}{7}$"]))
    assert any("same value" in p for p in same)
    assert not any("same value" in p for p in c.review(_q(options=[r"$2.56\times10^{-19}\,\text{J}$",
                                                                  r"$1.92\times10^{-19}\,\text{J}$", "$1$", "$2$"])))
    si = c.review(_q(section="english", qtype="sentence_improvement", stem="The plan is good, albeit with risks.",
                     options=["although with risks", "No improvement", "The plan is good, albeit with risks.", "x"]))
    assert any("underline" in p for p in si) and any("original sentence" in p for p in si)
    pj = c.review(_q(section="english", qtype="para_jumble", options=["PQRS", "QPSR", "RSPQ", "SRQP"], answer=0))
    assert any("PQRS" in p for p in pj)
    ri = c.review(_q(section="chemistry", qtype="reaction_identify", stem="Which molecule has zero dipole moment?"))
    assert any("reaction_identify" in p for p in ri)
    assert not any("reaction_identify" in p for p in c.review(_q(
        section="chemistry", qtype="reaction_identify",
        stem=r"Identify X: $\mathrm{C_6H_5NH_2}\xrightarrow{\text{NaNO}_2/\text{HCl}}X$ in the given sequence.")))
    lt = c.review(_q(solution="The order is QRPS, which corresponds to $B$."))
    assert any("option letters" in p for p in lt)
    worded = (r"2-Methylbutan-2-ol is heated with conc. $\mathrm{H_2SO_4}$ and the alkene formed is hydrogenated "
              r"over Ni. Identify the product.")
    assert not any("reaction_identify" in p for p in c.review(_q(section="chemistry", qtype="reaction_identify",
                                                                 stem=worded)))
    bare = c.review(_q(section="chemistry", qtype="match_list",
                       stem="Match each substance with its behaviour towards benzenesulphonyl chloride."))
    assert any("List-I and List-II are missing" in p for p in bare)
    table = "Match List-I with List-II.\\n\\n| List-I | List-II |\\n|---|---|\\n| A. x | I. 1 |\\n| B. y | II. 2 |"
    assert not any("match_list" in p for p in c.review(_q(section="chemistry", qtype="match_list", stem=table)))


def test_render_fixes_escaped_newlines_and_list_numbers():
    from app.render.html import md, option_layout

    html = md("Match.\\n\\n| List-I | List-II |\\n|---|---|\\n| A | 1 |")
    assert "<table>" in html and "\\n" not in html
    html = md("1. First sentence.\nP. Middle.\n6. Last sentence.")
    assert "6. Last sentence." in html and "<ol" not in html
    assert "\\nu" in md(r"Frequency $\nu$ here.")
    assert option_layout(_q(options=[r"$\Delta H=\Delta U-RT$", r"$\Delta H=\Delta U-2RT$",
                                     r"$\Delta H=\Delta U+2RT$", r"$\Delta H=\Delta U$"])) == 2


def test_duplicate_index_sees_math_heavy_stems(tmp_store):
    a = ("The area of the region in the first quadrant bounded by the coordinate axes and the parabola $y=4-x^{2}$ is")
    b = ("Find the area of the region in the first quadrant bounded by the curve $y=4-x^{2}$ and the coordinate axes.")
    tmp_store.reserve("p1:118", a)
    assert tmp_store.is_duplicate(b) == "p1:118"
    assert tmp_store.is_duplicate("Find the area of the region bounded by $y=x^{3}$ and the line $y=8$ and the y-axis.") is None
    # Short maths stems share generic trigrams ("value of int", "int 0 1"): only the same expression is a repeat.
    tmp_store.reserve("p2:116", r"The value of $\int_{0}^{1} x^{2}\ln\left(\frac{1}{x}\right)\,dx$ is")
    assert tmp_store.is_duplicate(r"The value of $\int_{0}^{1} x\ln(1+x)\,dx$ is") is None
    assert tmp_store.is_duplicate(r"Evaluate $\int_0^1 x^2 \ln(1/x)\, dx$.") == "p2:116"
    assert "x^{2}" in tmp_store.stem_of("p2:116")


class FlawedOnceClient(FakeClient):
    """Verifier always disagrees on the first version of one slot and the arbiter calls it flawed."""

    def __init__(self, slot: int):
        super().__init__(disagree_once=set())
        self.slot, self.seen = slot, 0

    async def chat_json(self, *, agent, model, system, user, **kw):
        if agent in ("verifier", "verifier2", "arbiter") and f"Original question {self.slot} " in user:
            self.ledger.add(agent, {"cost": 0.0004})
            if agent == "arbiter":
                return {"answer": "X", "solution": ""}
            self.seen += 1
            if self.seen <= 3:  # the writer's first three versions are all wrong
                return {"answer": "B", "confidence": 0.9, "working": "no option fits"}
        return await super().chat_json(agent=agent, model=model, system=system, user=user, **kw)


def test_flawed_question_is_rewritten_not_printed(tmp_store):
    client = FlawedOnceClient(slot=95)
    paper = asyncio.run(Orchestrator(tmp_store, emit=lambda e: None, client=client).run(
        GenerationRequest(level="reference", seed=11), "flawtest"))
    q95 = next(q for q in paper.questions if q.number == 95)
    assert q95.verified is True and 95 not in paper.stats["unverified_numbers"]
    assert client.seen == 4


class QualityClient(FakeClient):
    """The examiner finds one correct question too easy for its hard slot (and a messy one) the first time."""

    def __init__(self, slot: int):
        super().__init__(disagree_once=set())
        self.slot, self.flagged, self.writer_users = slot, False, []

    async def chat_json(self, *, agent, model, system, user, **kw):
        if agent.startswith("writer"):
            self.writer_users.append(user)
        r = await super().chat_json(agent=agent, model=model, system=system, user=user, **kw)
        if agent == "verifier":
            if f"Original question {self.slot} " in user and not self.flagged:
                self.flagged = True
                r = {**r, "difficulty": "easy", "issues": ["messy_numbers", "ambiguous"]}
        return r


def test_substandard_question_is_repaired(tmp_store):
    slots = plan("reference", 11)
    hard = next(s for s in slots if s.section == "physics" and s.difficulty == "hard" and not s.bonus)
    client = QualityClient(hard.number)
    paper = asyncio.run(Orchestrator(tmp_store, emit=lambda e: None, client=client).run(
        GenerationRequest(level="reference", seed=11), "qualtest"))
    # Only the real defect (ambiguity) sends it back; the difficulty and style ratings are recorded, not enforced.
    assert paper.stats["quality_repairs"] == 1
    assert paper.stats["rejection_reasons"]["quality: ambiguous"] == 1
    assert "quality: difficulty" not in paper.stats["rejection_reasons"]
    assert "quality: messy_numbers" not in paper.stats["rejection_reasons"]
    assert paper.stats["quality_flags"]["messy_numbers"] == 1
    assert paper.stats["difficulty_check"]["hard->easy"] == 1
    repair = [u for u in client.writer_users if "REPAIR (previous version" in u]
    assert repair and f"#{hard.number}: REPAIR" in repair[0] and "exactly one option" in repair[0]
    q = next(q for q in paper.questions if q.number == hard.number)
    assert q.verified and q.attempts == 2


def test_planner_rotates_subtopics_and_keeps_numericals_computable():
    from app.agents.planner import blueprint

    first = plan("reference", 3)
    used = {(s.topic, s.subtopic) for s in first if s.section in ("physics", "chemistry", "mathematics")}
    second = plan("reference", 4, recent=used)
    again = [s for s in second if (s.topic, s.subtopic) in used]
    assert len(again) <= 15, len(again)  # was ~half the paper before rotation
    no_num = {(t["t"], x) for sec in ("physics", "chemistry", "mathematics")
              for t in blueprint()["topics"][sec] for x in t.get("no_numeric", [])}
    for seed in range(20):
        for s in plan("hardest", seed):
            assert not (s.qtype == "numerical_mcq" and (s.topic, s.subtopic) in no_num), s
            assert not (s.qtype == "reaction_identify" and s.topic == "Redox and electrochemistry"), s


def test_writer_sees_questions_already_used(tmp_store):
    from app.agents.prompts import writer_user

    u = writer_user("physics", "reference", [{"number": 3, "topic": "Optics", "subtopic": "lens", "qtype": "numerical_mcq",
                                              "difficulty": "easy"}], [], None, {3: ["A lens of focal length 20 cm ..."]})
    assert "already used (do not repeat or paraphrase): A lens of focal length 20 cm" in u


def test_reasoning_composition_follows_real_papers():
    """Every paper has the LR groups of the 2025/26 papers in their ranges; word-knowledge items go to the writer."""
    from app.agents import planner
    from app.figures.registry import PICTURE_GENERATORS

    comp = planner.blueprint()["reasoning"]["composition"]["groups"]
    member_group = {(m.get("gen") or m.get("llm")): g for g in comp for m in g["members"]}
    for seed in range(12):
        for level in ("reference", "hardest"):
            lr = [s for s in planner.plan(level, seed) if s.section == "reasoning"]
            assert len(lr) == 20
            counts = Counter(member_group[s.generator or s.qtype]["group"] for s in lr
                             if s.generator not in PICTURE_GENERATORS)
            for g in comp:
                assert g["min"] <= counts[g["group"]] <= g["max"], (g["group"], counts)
            llm = [s for s in lr if not s.generator]
            assert 2 <= len(llm) <= 6 and all(s.qtype in ("analogy", "odd_one_out", "logical_sequence",
                                                          "word_formation") for s in llm)


def test_generated_lr_forms_rotate_between_papers(tmp_store):
    """A text generator draws again when its form was printed by a recent paper (or earlier in this paper)."""
    from app.models import SlotSpec

    orch = Orchestrator(tmp_store, emit=lambda e: None, client=FakeClient(set()))
    avoid: set = set()
    slot = SlotSpec(number=80, section="reasoning", topic="Series", qtype="lr_number_series", subtopic="lr_number_series",
                    generator="lr_number_series", difficulty="medium")
    subs = [orch._figure_question(slot, 1000 + k, avoid).subtopic for k in range(6)]
    assert len(set(subs)) == 6 and all(("Picture items", s) in avoid for s in subs)


def test_syllogism_engine_textbook_cases():
    from app.figures.lr_text import _holds, _models

    def follows(sts, c, n=3):
        ms = [m for m in _models(n) if all(_holds(m, s) for s in sts)]
        return all(_holds(m, c) for m in ms), any(_holds(m, c) for m in ms)

    A, B, C = 0, 1, 2
    assert follows([("all", A, B), ("all", B, C)], ("all", A, C)) == (True, True)
    assert follows([("all", A, B), ("all", B, C)], ("some", C, A)) == (True, True)  # existential import
    assert follows([("some", A, B), ("some", B, C)], ("some", A, C)) == (False, True)
    assert follows([("all", A, B), ("no", B, C)], ("no", A, C)) == (True, True)
    assert follows([("all", A, B), ("no", A, C)], ("all", B, C)) == (False, False)  # some B (the A's) are not C
    assert follows([("some", A, B), ("no", B, C)], ("somenot", A, C)) == (True, True)


def test_blood_relation_naming():
    from app.figures.lr_text import _Fam

    def rel(steps, g="m"):
        f = _Fam()
        x = f.new(g)
        node = x
        for st in steps:
            node = f.step(node, st)
        return f.name(node, x)

    assert rel(["mother", "brother"]) == "Uncle"
    assert rel(["father", "sister", "son"]) == "Cousin"
    assert rel(["wife", "brother"]) == "Brother-in-law"
    assert rel(["son", "wife"]) == "Daughter-in-law"
    assert rel(["brother", "daughter"]) == "Niece"
    assert rel(["father", "wife"]) == "Mother"
    assert rel(["husband", "mother"], g="f") == "Mother-in-law"
    assert rel(["daughter", "son"], g="f") == "Grandson"


def test_text_generators_scale_with_difficulty():
    """Hard items compose operations: hard letter codes use a rearrangement plus a letter map, hard syllogisms have
    three premises, hard blood relations a four-link chain."""
    from app.figures.lr_text import TEXT_GENERATORS as G

    for seed in range(20):
        r = random.Random(seed)
        assert G["lr_letter_coding"](r, "easy").subtopic.split(":")[1] in ("id+shift", "id+opp", "rev+shift")
        assert G["lr_syllogism"](r, "hard").subtopic.startswith("syllogism:3st")
        assert G["lr_blood_relation"](r, "hard").subtopic.endswith("4")
        assert G["lr_missing_number"](r, "easy").subtopic.split(":")[1] in ("a+b", "a*b", "2(a+b)")


def test_writer_thinks_longer_on_hard_slots_and_survives_a_failed_fallback(monkeypatch):
    from app.agents.writer import SectionWriterAgent
    from app.llm.openrouter import LLMError
    from app.models import SlotSpec

    calls = []

    class C:
        async def chat_json(self, *, agent, model, system, user, reasoning_effort=None, **kw):
            calls.append((model, reasoning_effort))
            if reasoning_effort == "boom":
                raise LLMError("timed out")
            return {"questions": [{"number": 1, "stem": "s" * 30, "options": ["1", "2", "3", "4"], "answer": "A",
                                   "solution": "x"}]}

    monkeypatch.setattr(config, "WRITER_REASONING_EFFORT", "low")
    monkeypatch.setattr(config, "WRITER_REASONING_EFFORT_HARD", "medium")
    monkeypatch.setattr(config, "WRITER_FALLBACK_MODEL", "")
    slot = lambda d: [SlotSpec(number=1, section="physics", topic="Kinematics", qtype="numerical_mcq", difficulty=d)]
    w = SectionWriterAgent(C(), "physics", "hardest", random.Random(0))
    asyncio.run(w.write(slot("hard")))
    asyncio.run(w.write(slot("medium")))
    assert [e for _, e in calls] == ["medium", "low"]
    assert asyncio.run(SectionWriterAgent(C(), "physics", "reference", random.Random(0)).write(slot("hard")))
    assert calls[-1][1] == "low"  # reference papers keep the cheap budget
    calls.clear()
    monkeypatch.setattr(config, "WRITER_FALLBACK_EFFORT", "boom")  # the fallback call fails: the primary still writes
    out = asyncio.run(w.write(slot("medium"), fallback=True))
    assert [e for _, e in calls] == ["boom", "low"] and not isinstance(out[1], str)
    assert calls[0][0] == config.WRITER_MODEL


def test_writer_balances_braces_in_math():
    from app.agents.writer import _fix_braces

    assert _fix_braces(r"at $600\ \mathrm{K}}$ and $R=8.3\ \mathrm{J\ mol^{-1}}$") == \
        r"at $600\ \mathrm{K}$ and $R=8.3\ \mathrm{J\ mol^{-1}}$"
    assert _fix_braces(r"$\frac{1}{2$ and $\{x\}$") == r"$\frac{1}{2}$ and $\{x\}$"
    assert _fix_braces(r"costs \$5 and $x^{2}$") == r"costs \$5 and $x^{2}$"


def test_pcm_slot_carries_a_real_paper_anchor_and_link():
    """Each physics/chemistry/maths slot is written in the form and voice of one real BITSAT item of its topic and
    kind; a hard slot on a harder paper also names a second chapter to join."""
    from app.agents.prompts import writer_user
    from app.agents.writer import SectionWriterAgent, exemplar_form, exemplar_id
    from app.models import SlotSpec

    w = SectionWriterAgent(None, "chemistry", "hardest", random.Random(3), recent_anchors=set())
    slots = [SlotSpec(number=40 + i, section="chemistry", topic="Aldehydes, ketones and carboxylic acids", qtype=q,
                      subtopic="aldol condensation", difficulty="hard", link="Hydrocarbons")
             for i, q in enumerate(["reaction_identify", "numerical_mcq", "conceptual_mcq"])]
    anchors = [w._anchor(s) for s in slots]
    assert len({exemplar_id(a) for a in anchors}) == 3  # never the same anchor twice in a paper
    assert exemplar_form(anchors[0]) == "reaction"
    assert w._anchor(slots[0]) is anchors[0]  # kept across repairs
    specs = [dict(s.model_dump(), anchor=a) for s, a in zip(slots, anchors)]
    text = writer_user("chemistry", "hardest", specs, [], None)
    assert text.count("MODEL ITEM (real BITSAT") == 3 and "link idea: Hydrocarbons" in text
    assert "Reference questions from real BITSAT papers" not in text  # anchors replace the shared examples
    q = w._to_question(slots[0], {"stem": "x" * 30, "options": ["a", "b", "c", "d"], "answer": "A", "solution": "y"})
    assert q.anchor == exemplar_id(anchors[0])


def test_hard_link_only_on_harder_levels():
    for level, expect in (("reference", False), ("harder", True), ("hardest", True)):
        slots = [s for s in plan(level, 9) if s.section in ("physics", "chemistry", "mathematics")]
        assert any(s.link for s in slots) == expect
        assert all(s.difficulty == "hard" for s in slots if s.link)


class CrashingClient(FakeClient):
    """Dies (like a server restart) after a number of writer calls."""

    def __init__(self, writer_calls: int):
        super().__init__(set())
        self.limit = writer_calls

    async def chat_json(self, *, agent, **kw):
        if agent.startswith("writer") and self.calls["writer:any"] >= self.limit:
            raise RuntimeError("server stopped")
        if agent.startswith("writer"):
            self.calls["writer:any"] += 1
        return await super().chat_json(agent=agent, **kw)


def test_resume_keeps_accepted_questions(tmp_store):
    saved = []
    orch = Orchestrator(tmp_store, emit=lambda ev: None, client=CrashingClient(writer_calls=6),
                        on_checkpoint=saved.append)
    with pytest.raises(RuntimeError):
        asyncio.run(orch.run(GenerationRequest(level="reference", seed=11), "resumed"))
    orch.save_checkpoint(force=True)
    cp = json.loads(json.dumps(saved[-1]))  # survives the database round trip
    kept = {d["number"]: d["stem"] for d in cp["results"]}
    assert 0 < len(kept) < 142 and cp["seed"] == 11

    client = FakeClient(set())
    events = []
    orch2 = Orchestrator(tmp_store, emit=events.append, client=client, checkpoint=cp)
    paper = asyncio.run(orch2.run(GenerationRequest(level="reference"), "resumed"))
    assert [q.number for q in paper.questions] == list(range(1, 143))
    stems = {q.number: q.stem for q in paper.questions}
    assert all(stems[n] == s for n, s in kept.items())  # nothing accepted before was rewritten
    written = sum(v for k, v in client.calls.items() if k.startswith("writer"))
    assert written and paper.seed == 11
    assert any(e["type"] == "stage" and e["message"].startswith("Resuming") for e in events)
