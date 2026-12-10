"""Orchestrator: runs planner -> figure generators + section writers -> critic -> verifier -> figure engine ->
assembler -> renderer."""
from __future__ import annotations

import asyncio
import random
import secrets
import time
from collections import defaultdict
from typing import Awaitable, Callable

from .. import config
from ..figures.engine import FigureAgent
from ..figures.registry import PICTURE_GENERATORS, generate as generate_figure
from ..llm.openrouter import BudgetExceeded, CostLedger, OpenRouterClient
from ..models import GenerationRequest, Paper, Question, SECTION_TITLES, SlotSpec
from ..store import Store
from . import planner
from .assembler import assemble
from .critic import CriticAgent
from .verifier import SolverAgent, Verdict
from .writer import SectionWriterAgent

Emit = Callable[[dict], Awaitable[None] | None]
CHECKPOINT_EVERY_S = 3.0
SECTION_ORDER = ["physics", "chemistry", "english", "reasoning", "mathematics"]


class GenerationFailed(RuntimeError):
    pass


class Orchestrator:
    def __init__(self, store: Store, emit: Emit, client: OpenRouterClient | None = None,
                 checkpoint: dict | None = None, on_checkpoint: Callable[[dict], None] | None = None):
        """checkpoint: state saved by an earlier attempt at this run (checkpoint_state()); its plan and accepted
        questions are kept and only the missing slots are produced. on_checkpoint receives the state as it changes."""
        self.store = store
        self._restore = checkpoint
        self._on_checkpoint = on_checkpoint
        self._saved_at = 0.0
        self.seed: int | None = None
        self.slots: list[SlotSpec] | None = None
        self._emit_cb = emit
        self.ledger = client.ledger if client else CostLedger()
        self.client = client
        self.results: dict[int, Question] = {}
        self.progress: dict[str, list[int]] = {}
        self.stats = defaultdict(int)
        self.figures: FigureAgent | None = None
        self.figure_notes: dict[int, list[str]] = {}
        self.reasons = defaultdict(int)  # why candidates were sent back, for tuning (stats["rejection_reasons"])
        self.past: dict[tuple[str, str], list[str]] = {}
        self.flags = defaultdict(int)  # examiner style findings on accepted items (not used to reject)
        self.difficulty_check = defaultdict(int)  # "slot->rated" counts: did the intended difficulty land?
        self.level = "reference"

    async def emit(self, ev: dict) -> None:
        ev.setdefault("ts", time.time())
        ev["cost"] = round(self.ledger.total, 5)
        r = self._emit_cb(ev)
        if asyncio.iscoroutine(r):
            await r

    async def log(self, agent: str, message: str, level: str = "info", section: str | None = None) -> None:
        ev = {"type": "log", "agent": agent, "level": level, "message": message}
        if section:
            ev["section"] = section
        await self.emit(ev)

    @staticmethod
    def _qs(nums) -> str:
        """Compact question list: Q12-15, Q18."""
        nums = sorted(nums)
        out, i = [], 0
        while i < len(nums):
            j = i
            while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
                j += 1
            out.append(f"Q{nums[i]}" if i == j else f"Q{nums[i]}-{nums[j]}")
            i = j + 1
        return ", ".join(out)

    @staticmethod
    def _short(text: str, n: int = 160) -> str:
        text = " ".join(str(text).split())
        return text if len(text) <= n else text[: n - 1] + "…"

    async def _section_progress(self, section: str) -> None:
        qs = [q for q in self.results.values() if q.section == section]
        total = self.progress[section][1]
        await self.emit({"type": "progress", "agent": f"writer:{section}", "section": section, "done": len(qs), "total": total,
                         "numbers": sorted(q.number for q in qs),
                         "flagged_numbers": sorted(q.number for q in qs if q.verified is False)})
        await self._counters()

    async def _counters(self) -> None:
        """Pipeline-wide counters for the progress UI (every agent, every stage)."""
        await self.emit({
            "type": "counters",
            "accepted": len(self.results),
            "total": sum(t for _, t in self.progress.values()) or 142,
            "figures": sum(1 for q in self.results.values() if q.source == "generator"),
            "written": self.stats["written"],
            "writer_calls": self.stats["writer_calls"],
            "critic_rejections": self.stats["critic_rejections"],
            "verify_calls": self.stats["verify_calls"],
            "verifier_passes": self.stats["verifier_passes"],
            "verifier_rejections": self.stats["verifier_rejections"],
            "arbitrations": self.stats["arbitrations"],
            "regenerations": self.stats["regenerations"],
            "figures_drawn": self.stats["figures_drawn"],
            "figure_failures": self.stats["figure_failures"],
            "flagged": sum(1 for q in self.results.values() if q.verified is False),
        })

    # ------------------------------------------------------------------ checkpoints
    def checkpoint_state(self) -> dict | None:
        """Everything needed to pick the run up again: the plan, the accepted questions and the running tallies."""
        if self.slots is None:
            return None
        return {
            "version": 1, "seed": self.seed, "slots": [s.model_dump() for s in self.slots],
            "results": [q.model_dump(mode="json") for q in self.results.values()],
            "stats": dict(self.stats), "reasons": dict(self.reasons), "flags": dict(self.flags),
            "difficulty_check": dict(self.difficulty_check),
            "figure_notes": {str(k): v for k, v in self.figure_notes.items()},
            "llm": self.ledger.summary(),
        }

    def save_checkpoint(self, force: bool = False) -> None:
        if not self._on_checkpoint or (not force and time.time() - self._saved_at < CHECKPOINT_EVERY_S):
            return
        state = self.checkpoint_state()
        if state is None:
            return
        self._saved_at = time.time()
        try:
            self._on_checkpoint(state)
        except Exception:  # bookkeeping must never break a generation
            import traceback
            traceback.print_exc()

    def _load_checkpoint(self, cp: dict, paper_id: str) -> None:
        self.seed = cp["seed"]
        self.slots = [SlotSpec.model_validate(d) for d in cp["slots"]]
        results = {q.number: q for q in (Question.model_validate(d) for d in cp.get("results", []))}
        # A passage group is written and accepted as a whole: drop one caught half-accepted.
        for g in {s.group for s in self.slots if s.group}:
            members = [s.number for s in self.slots if s.group == g]
            if not all(n in results for n in members):
                for n in members:
                    results.pop(n, None)
        for q in results.values():
            self._accept(q, paper_id)
        self.stats.update(cp.get("stats", {}))
        self.reasons.update(cp.get("reasons", {}))
        self.flags.update(cp.get("flags", {}))
        self.difficulty_check.update(cp.get("difficulty_check", {}))
        self.figure_notes.update({int(k): v for k, v in cp.get("figure_notes", {}).items()})

    # ------------------------------------------------------------------ pipeline
    async def run(self, req: GenerationRequest, paper_id: str) -> Paper:
        own_client = self.client is None
        if own_client:
            self.client = OpenRouterClient(self.ledger)
        self.figures = FigureAgent(self.client)
        try:
            self.level = req.level
            self.past = self.store.past_stems(8)
            if self._restore:
                self._load_checkpoint(self._restore, paper_id)
                seed, slots = self.seed, self.slots
                rng = random.Random(secrets.randbelow(2**31))  # fresh draws for the slots still to write
                await self.emit({"type": "stage", "stage": "planning", "message": f"Resuming: kept the plan (seed={seed}) "
                                 f"and {len(self.results)} of {len(slots)} accepted questions"})
            else:
                seed = req.seed if req.seed is not None else secrets.randbelow(2**31)
                rng = random.Random(seed)
                await self.emit({"type": "stage", "stage": "planning", "message": f"Planning 142 slots (level={req.level}, seed={seed})"})
                # Rotate sub-topics away from the last papers, and show the writer what was already asked.
                slots = planner.plan(req.level, seed, self.store.recent_subtopics(3))
                self.seed, self.slots = seed, slots
            for sec in SECTION_ORDER:
                n = sum(1 for s in slots if s.section == sec)
                self.progress[sec] = [0, n]
            await self.emit({"type": "plan", "slots": [s.model_dump(include={"number", "section", "topic", "qtype", "difficulty", "bonus"}) for s in slots]})
            self.save_checkpoint(force=True)

            # LR engine: picture items and rule-based text items built by code (no LLM cost, keys correct by construction).
            await self.emit({"type": "stage", "stage": "figures", "message": "Drawing figure-based reasoning items"})
            recent = self.store.recent_subtopics(3)
            todo = [s for s in slots if s.generator and s.number not in self.results]
            for s in todo:
                self.results[s.number] = self._figure_question(s, rng.randrange(2**31), recent)
            nfig = len(todo)
            npic = sum(1 for s in todo if s.generator in PICTURE_GENERATORS)
            if nfig:
                await self.log("figure", f"Built {nfig} reasoning items by code ({npic} picture items, {nfig - npic} text "
                               "items: coding, series, syllogisms, ...); answers correct by construction")
            for sec in SECTION_ORDER:  # every section's ledger starts from what is already accepted (all but LR: none)
                await self._section_progress(sec)
            self.save_checkpoint(force=True)

            critic = CriticAgent(self.store, paper_id)
            solver = SolverAgent(self.client)
            await self.emit({"type": "stage", "stage": "writing", "message": "Section writers and verifier running in parallel"})

            tasks = []
            recent_anchors = self.store.recent_anchors(3)
            for sec in SECTION_ORDER:
                sec_slots = [s for s in slots if s.section == sec and not s.generator and s.number not in self.results]
                if not sec_slots:
                    continue
                writer = SectionWriterAgent(self.client, sec, req.level, random.Random(rng.randrange(2**31)),
                                            recent_anchors=recent_anchors)
                # Hard slots are written together, so the deeper reasoning budget (or WRITER_MODEL_HARD) goes only to
                # the batches that need it.
                sec_slots.sort(key=lambda s: s.difficulty != "hard")
                for batch in self._batches(sec_slots):
                    tasks.append(self._process_batch(batch, writer, critic, solver, paper_id))
            await asyncio.gather(*tasks)

            missing = [s.number for s in slots if s.number not in self.results]
            if missing:
                raise GenerationFailed(f"could not produce questions {missing}")

            await self.emit({"type": "stage", "stage": "assembling", "message": "Balancing answer key and assembling paper"})
            ordered, astats = assemble(self.results, rng)
            title = req.title or f"{config.APP_TITLE} – Set {paper_id[:6].upper()}"
            verified = sum(1 for q in ordered if q.verified)
            unverified = [q.number for q in ordered if q.verified is False]
            stats = {
                **astats,
                "verified": verified,
                "unverified_numbers": unverified,
                "generator_items": sum(1 for q in ordered if q.source == "generator"),
                "regenerations": self.stats["regenerations"],
                "critic_rejections": self.stats["critic_rejections"],
                "verifier_rejections": self.stats["verifier_rejections"],
                "arbitrations": self.stats["arbitrations"],
                "second_opinion_rejections": self.stats["second_opinion_rejections"],
                "quality_repairs": self.stats["quality_repairs"],
                "rejection_reasons": dict(sorted(self.reasons.items(), key=lambda kv: -kv[1])),
                "quality_flags": dict(self.flags),
                "difficulty_check": dict(sorted(self.difficulty_check.items())),
                "figures_drawn": self.stats["figures_drawn"],
                "figure_failures": self.stats["figure_failures"],
                "figure_problems": {str(n): p for n, p in sorted(self.figure_notes.items())},
                "llm": self.ledger.summary(),
                "sections": {SECTION_TITLES[s]: sum(1 for q in ordered if q.section == s) for s in SECTION_ORDER},
            }
            paper = Paper(id=paper_id, title=title, level=req.level, seed=seed, questions=ordered,
                          cost_usd=round(self.ledger.total, 5), stats=stats,
                          show_section_headers=req.show_section_headers)
            return paper
        finally:
            if own_client and self.client:
                await self.client.aclose()

    def _batches(self, slots: list[SlotSpec]) -> list[list[SlotSpec]]:
        size = config.WRITER_BATCH_SIZE
        out, cur = [], []
        for s in slots:
            cur.append(s)
            # never split a passage group across batches
            if len(cur) >= size and not (s.group and any(x.group == s.group for x in slots[slots.index(s) + 1:])):
                out.append(cur)
                cur = []
        if cur:
            out.append(cur)
        return out

    def _figure_question(self, s: SlotSpec, seed: int, avoid: set) -> Question:
        """A code-built item. Text generators report the rule/form they used: a form the last papers (or this paper)
        already printed is drawn again, so the same kind of coding or series does not come back paper after paper."""
        it, last_err = None, None
        for k in range(10):
            try:
                cand = generate_figure(s.generator, seed + 7919 * k, s.difficulty)
            except Exception as e:  # a generator that cannot build this seed: try the next one
                last_err = e
                continue
            it = it or cand
            if cand.subtopic is None or ("Picture items", cand.subtopic) not in avoid:  # pictures rotate in the planner
                it = cand
                break
        if it is None:
            raise GenerationFailed(f"Q{s.number}: generator {s.generator} failed: {last_err}")
        sub = it.subtopic or s.subtopic
        avoid.add(("Picture items", sub))
        return Question(
            number=s.number, section=s.section, topic=it.topic, subtopic=sub, qtype=it.qtype,
            difficulty=s.difficulty, stem=it.stem, options=it.options, option_svgs=it.option_svgs, figure_svg=it.figure_svg,
            answer=it.answer, solution=it.solution, source="generator", verified=None,
        )

    async def _process_batch(self, batch: list[SlotSpec], writer: SectionWriterAgent, critic: CriticAgent,
                             solver: SolverAgent, paper_id: str) -> None:
        pending = list(batch)
        feedback: dict[int, str] = {}
        last_candidate: dict[int, Question] = {}
        figure_only: dict[int, Question] = {}  # candidates whose text passed and only the figure failed
        arbitrated: set[int] = set()  # id() of candidates already sent to the arbiter
        quality_tried: set[int] = set()  # slots already sent back once for a quality repair
        attempt = 0
        max_attempts = 1 + config.MAX_REGENERATIONS
        while pending:
            attempt += 1
            soft = self.ledger.total >= config.BUDGET_SOFT_CAP
            fb = "\n".join(f"#{n}: {feedback[n]}" for n in sorted(feedback) if n in {s.number for s in pending}) or None
            fallback = attempt >= max_attempts  # last regular attempt and extra attempts use a different writer model
            self.stats["writer_calls"] += 1
            sec = writer.section
            model = (config.WRITER_FALLBACK_MODEL or config.WRITER_MODEL) if fallback else config.WRITER_MODEL
            topics = ", ".join(dict.fromkeys(s.topic for s in pending))
            await self.log(writer.name, f"{self._qs(s.number for s in pending)}: drafting (attempt {attempt}, "
                           f"{model.split('/')[-1]}) · {self._short(topics, 120)}", section=sec)
            t0, c0 = time.time(), self.ledger.total
            try:
                avoid = {s.number: self.past.get((s.topic, s.subtopic), []) for s in pending if s.subtopic}
                written = await writer.write(pending, feedback=fb, fallback=fallback, avoid=avoid)
            except BudgetExceeded as e:
                await self.log(writer.name, str(e), "error", section=sec)
                written = {s.number: "budget exhausted" for s in pending}
            ok = sum(1 for s in pending if not isinstance(written[s.number], str))
            await self.log(writer.name, f"{self._qs(s.number for s in pending)}: {ok}/{len(pending)} drafted in "
                           f"{time.time() - t0:.0f}s (+${self.ledger.total - c0:.4f})",
                           "info" if ok == len(pending) else "warn", section=sec)

            accepted: list[Question] = []
            failed: list[SlotSpec] = []
            for s in pending:
                res = written[s.number]
                if isinstance(res, str):
                    await self.log(writer.name, f"Q{s.number}: no usable draft: {self._short(res)}", "warn", section=sec)
                    feedback[s.number] = "NEW: " + res
                    self.reasons["writer: " + res.split(":")[0][:40]] += 1
                    failed.append(s)
                    continue
                res.attempts = attempt
                self.stats["written"] += 1
                problems = critic.review(res)
                if problems and attempt >= max_attempts + config.EXTRA_ATTEMPTS \
                        and all(pr.startswith("too similar") for pr in problems):
                    # Last attempt: a resemblance to an earlier paper must not leave a hole that fails the whole paper.
                    await self.log("critic", f"Q{s.number}: resembles an earlier question; kept on the last attempt",
                                   "warn", section=sec)
                    problems = []
                if problems:
                    self.stats["critic_rejections"] += 1
                    await self.log("critic", f"Q{s.number}: rejected: {self._short('; '.join(problems), 220)}",
                                   "warn", section=sec)
                    for pr in problems:
                        self.reasons["critic: " + pr.split(" (")[0].split(":")[0][:50]] += 1
                    similar = any("similar" in pr for pr in problems)
                    feedback[s.number] = ("NEW: " if similar else self._repair_prefix(res)) + "critic: " + "; ".join(problems)
                    if not similar:
                        last_candidate.setdefault(s.number, res)
                    failed.append(s)
                    continue
                accepted.append(res)
            if accepted:
                await self.log("critic", f"{self._qs(q.number for q in accepted)}: passed checks", section=sec)

            # Independent verification (blind solve) of accepted questions.
            skip_verify = soft and writer.section in ("english", "reasoning")
            verdicts = {}
            if accepted and not skip_verify:
                self.stats["verify_calls"] += len(accepted)
                await self._counters()
                try:
                    await self.log("verifier", f"{self._qs(q.number for q in accepted)}: blind-solving", section=sec)
                    t0 = time.time()
                    vs = await asyncio.gather(*(solver.solve(q) for q in accepted))
                    verdicts = {q.number: v for q, v in zip(accepted, vs)}
                    for q, v in zip(accepted, vs):
                        rated = f", rated {v.difficulty}" if v.difficulty else ""
                        issues = f", issues: {', '.join(v.issues)}" if v.issues else ""
                        if v.answer == "?":
                            await self.log("verifier", f"Q{q.number}: solver call failed", "warn", section=sec)
                        elif v.agrees:
                            await self.log("verifier", f"Q{q.number}: agrees with key {q.answer_letter} "
                                           f"(conf {v.confidence:.2f}{rated}{issues})", section=sec)
                        else:
                            await self.log("verifier", f"Q{q.number}: got {v.answer}, key is {q.answer_letter}{rated}: "
                                           f"{self._short(v.working, 140)}", "warn", section=sec)
                    await self.log("verifier", f"{self._qs(q.number for q in accepted)}: solved in "
                                   f"{time.time() - t0:.0f}s", section=sec)
                    await self._second_opinion(accepted, verdicts, solver)
                except BudgetExceeded as e:
                    await self.log("verifier", str(e), "error")
                # A disagreement goes to the arbiter at once: the question may well be right, and a fresh question
                # would have the same chance of a slip. Only a question judged flawed goes back to the writer.
                disputed = [q for q in accepted if verdicts.get(q.number) is not None and not verdicts[q.number].agrees]
                for q in disputed:
                    v = verdicts[q.number]
                    self.stats["verifier_rejections"] += 1
                    await self.log("arbiter", f"Q{q.number}: settling dispute (key {q.answer_letter} vs {v.answer})",
                                   section=sec)
                    self.reasons["solver disagreed"] += 1
                    arbitrated.add(id(q))
                    await self._arbitrate(q, solver, writer.name, attempt, solver_ans=v.answer, working=v.working)
                    if q.verified:
                        verdicts[q.number] = Verdict(agrees=True, answer=q.answer_letter, confidence=1.0,
                                                     working="arbiter", difficulty=v.difficulty, issues=v.issues)
                    else:
                        self.reasons["arbiter: flawed"] += 1

            # Stem figures are drawn only once the text has been verified (paid coder + checker); the solver
            # worked from the drawing brief. A brief that cannot be drawn at all goes back to the writer.
            to_draw = [q for q in accepted if q.figure_spec and not q.figure_svg
                       and (verdicts.get(q.number) is None or verdicts[q.number].agrees)]
            fig_problems = dict(zip((q.number for q in to_draw),
                                    await asyncio.gather(*(self._draw_figure(q) for q in to_draw))))

            for q in accepted:
                v = verdicts.get(q.number)
                if fig_problems.get(q.number):
                    await self.log("figure", f"Q{q.number}: figure failed, text sent back", "warn", section=sec)
                    if v is not None:
                        self.stats["verifier_passes"] += 1
                    q.verified = True if v is not None else (None if skip_verify else False)
                    last_candidate[q.number] = figure_only[q.number] = q
                    feedback[q.number] = self._repair_prefix(q) + fig_problems[q.number]
                    self.reasons["figure could not be drawn"] += 1
                    failed.append(next(s for s in pending if s.number == q.number))
                    continue
                if v is None:
                    q.verified = None if skip_verify else False
                    q.verifier_note = None if not (q.verifier_note or "").startswith("figure: ") else q.verifier_note
                    self._accept(q, paper_id)
                    await self.log(writer.name, f"Q{q.number}: accepted ({'not verified, budget' if skip_verify else 'unverified, flagged'})",
                                   "info" if skip_verify else "warn", section=sec)
                    continue
                if v.agrees:
                    self.stats["verifier_passes"] += 1
                    q.verified = True
                    quality = (self._quality_problems(q, v)
                               if attempt < max_attempts and not soft and q.number not in quality_tried else [])
                    if not quality:
                        self._accept(q, paper_id)
                        await self.log(writer.name, f"Q{q.number}: accepted ✓ ({q.difficulty}, {self._short(q.topic, 40)})",
                                       "ok", section=sec)
                        continue
                    # Correct but below standard: repair it while attempts remain; it stays the fallback candidate.
                    self.stats["quality_repairs"] += 1
                    await self.log("verifier", f"Q{q.number}: correct but sent back for quality: "
                                   f"{self._short('; '.join(r.split(':')[0] for r in quality))}", "warn", section=sec)
                    quality_tried.add(q.number)  # one quality repair per slot; the repaired version is then accepted
                    for reason in quality:
                        self.reasons["quality: " + reason.split(":")[0]] += 1
                    arbitrated.add(id(q))
                    self._keep(last_candidate, q)
                    feedback[q.number] = self._repair_prefix(q) + " ".join(r.split(": ", 1)[-1] for r in quality)
                    failed.append(next(s for s in pending if s.number == q.number))
                    continue
                self._keep(last_candidate, q)
                q.verified = False
                q.verifier_note = f"solver chose {v.answer}: {v.working}"
                feedback[q.number] = self._repair_prefix(q) + (
                    f"An independent solver got {v.answer} ({v.working}) and the chief examiner found no single correct "
                    "option. Fix the data, options or wording so that exactly one option is correct, and verify it step by step."
                )
                failed.append(next(s for s in pending if s.number == q.number))

            # Passage groups regenerate together.
            failed_groups = {s.group for s in failed if s.group}
            if failed_groups:
                for s in pending:
                    if s.group in failed_groups and s not in failed:
                        self.results.pop(s.number, None)
                        failed.append(s)

            for s in pending:
                if s not in failed:
                    await self._section_progress(s.section)

            if not failed:
                break
            out_of_budget = self.ledger.total >= config.BUDGET_SOFT_CAP
            last_chance = out_of_budget or attempt >= max_attempts + config.EXTRA_ATTEMPTS
            if attempt >= max_attempts or out_of_budget:
                # Arbitrate the best candidate. A candidate judged flawed (or that failed the critic) is written again
                # while extra attempts and budget remain; only then is it kept, flagged for review, to avoid a hole.
                still = []
                for s in failed:
                    cand = last_candidate.get(s.number)
                    if cand is not None and not (s.group and any(f.group == s.group and f.number not in last_candidate for f in failed)):
                        if figure_only.get(s.number) is not cand and id(cand) not in arbitrated:
                            arbitrated.add(id(cand))
                            await self._arbitrate(cand, solver, writer.name, attempt)
                        if cand.verified is False and figure_only.get(s.number) is not cand and not last_chance \
                                and not s.group:
                            if (cand.verifier_note or "").startswith("solver chose "):
                                feedback[s.number] = (feedback.get(s.number, "") + " The arbiter found no single "
                                                      "correct option: write a new question whose key you verify "
                                                      "step by step.")
                            still.append(s)
                            continue
                        if cand.figure_spec and not cand.figure_svg and await self._draw_figure(cand):
                            cand.verified = False
                            await self.log("figure", f"Q{cand.number}: kept without its figure, flagged for review", "warn")
                        self._accept(cand, paper_id)
                        await self.log(writer.name, f"Q{cand.number}: accepted best candidate "
                                       f"({'verified' if cand.verified else 'flagged for review'})",
                                       "ok" if cand.verified else "warn", section=sec)
                        await self._section_progress(s.section)
                    else:
                        still.append(s)
                if not still or attempt >= max_attempts + config.EXTRA_ATTEMPTS:
                    if still:
                        await self.log(writer.name, f"gave up on {self._qs(s.number for s in still)}", "error", section=sec)
                    break
                failed = still
            self.stats["regenerations"] += len(failed)
            await self.log(writer.name, f"regenerating {self._qs(s.number for s in failed)} (attempt {attempt + 1})",
                           "warn", section=sec)
            await self._counters()
            pending = failed

    async def _second_opinion(self, accepted: list[Question], verdicts: dict, solver: SolverAgent) -> None:
        """Hard physics/chemistry/maths items need a second blind solver (another model family) to agree as well:
        a single verifier shares some misconceptions with the writer (e.g. YDSE slab shift in a liquid)."""
        if not config.SECOND_VERIFIER_MODEL or self.ledger.total >= config.BUDGET_SOFT_CAP:
            return
        hard = [q for q in accepted if q.difficulty == "hard" and q.section in ("physics", "chemistry", "mathematics")
                and verdicts.get(q.number) is not None and verdicts[q.number].agrees]
        if not hard:
            return
        self.stats["verify_calls"] += len(hard)
        await self.log("verifier", f"{self._qs(q.number for q in hard)}: second solver ({config.SECOND_VERIFIER_MODEL.split('/')[-1]}) on hard items",
                       section=hard[0].section)
        second = await asyncio.gather(*(solver.solve(q, model=config.SECOND_VERIFIER_MODEL) for q in hard))
        for q, v in zip(hard, second):
            if v.answer != "?" and not v.agrees:  # a failed call does not veto
                await self.log("verifier", f"Q{q.number}: second solver got {v.answer}, key is {q.answer_letter}: "
                               f"{self._short(v.working, 140)}", "warn", section=q.section)
                self.stats["second_opinion_rejections"] += 1
            elif v.answer != "?":
                await self.log("verifier", f"Q{q.number}: second solver agrees", section=q.section)
                verdicts[q.number] = v

    async def _draw_figure(self, q: Question) -> str | None:
        """Draw q's stem figure from its brief into q.figure_svg. Returns a problem for the writer when nothing could
        be drawn; a drawing the checker still objects to is kept (best effort) and its problems recorded."""
        spec = q.figure_spec
        check = config.CHECK_FIGURES and self.ledger.total < config.BUDGET_SOFT_CAP
        fr = await self.figures.draw(spec, q.stem, check=check)
        if fr.svg:
            q.figure_svg = fr.svg
            self.stats["figures_drawn"] += 1
            if fr.ok and not fr.problems:
                self.figure_notes.pop(q.number, None)
                await self.log("figure", f"Q{q.number}: {spec.kind} figure ok (${fr.cost:.4f})", "info", section=q.section)
            else:
                self.figure_notes[q.number] = fr.problems
                await self.log("figure", f"Q{q.number}: {spec.kind} figure with problems: {'; '.join(fr.problems)} "
                               f"(${fr.cost:.4f})", "warn", section=q.section)
            await self._counters()
            return None
        self.stats["figure_failures"] += 1
        await self.log("figure", f"Q{q.number}: {spec.kind} figure could not be drawn: "
                       f"{'; '.join(fr.problems) or 'code failed'}", "warn", section=q.section)
        await self._counters()
        return ("The figure could not be drawn from your description: " + "; ".join(fr.problems or ["code failed"])
                + ". Make the description simpler and exact.")

    async def _arbitrate(self, q: Question, solver: SolverAgent, agent: str, attempt: int,
                         solver_ans: str | None = None, working: str | None = None) -> None:
        """Writer and solver disagree: a high-effort arbiter decides the key (or judges the question flawed)."""
        note = q.verifier_note or ""
        if solver_ans is None:
            if not note.startswith("solver chose "):  # critic-only failure: nothing to arbitrate
                q.verified = False
                await self.log(agent, f"Q{q.number}: kept after {attempt} attempts, flagged for review", "warn", section=q.section)
                return
            solver_ans, _, working = note[len("solver chose "):].partition(": ")
        try:
            verdict, solution = await solver.arbitrate(q, solver_ans, working)
        except BudgetExceeded:
            verdict, solution = "X", ""
        self.stats["arbitrations"] += 1
        await self._counters()
        if verdict in "ABCD" and verdict:
            new = "ABCD".index(verdict)
            if new != q.answer:
                q.answer = new
                if solution:
                    q.solution = solution
                await self.log("arbiter", f"Q{q.number}: key corrected to {verdict}", "info", section=q.section)
            else:
                await self.log("arbiter", f"Q{q.number}: setter's key {verdict} upheld", "info", section=q.section)
            q.verified = True
            if not note.startswith("figure: "):
                q.verifier_note = f"arbitrated ({verdict})"
        else:
            q.verified = False
            q.verifier_note = f"solver chose {solver_ans}: {working}"
            await self.log("arbiter", f"Q{q.number}: question judged flawed; sent back for repair", "warn", section=q.section)

    # Only defects that make a correct item unfit to print send it back. Difficulty and style ratings come from one
    # model's judgement: used as gates they caused most rewrites without making the papers better, so they are
    # recorded (stats["difficulty_check"], stats["quality_flags"]) and difficulty is set at writing time instead.
    _REPAIR_ISSUES = {
        "out_of_syllabus": "out_of_syllabus: it needs content outside the NCERT class 11-12 syllabus; use only NCERT "
                           "formulas and facts.",
        "ambiguous": "ambiguous: an expert could defend another option; state the missing condition or change the "
                     "item so exactly one option is defensible.",
    }

    def _quality_problems(self, q: Question, v: Verdict) -> list[str]:
        """Moderator findings that make a correct question unfit to print as it is; other findings are only counted."""
        for i in v.issues:
            if i not in self._REPAIR_ISSUES:
                self.flags[i] += 1
        if v.difficulty and q.source == "llm" and q.section in ("physics", "chemistry", "mathematics", "reasoning"):
            self.difficulty_check[f"{q.difficulty}->{v.difficulty}"] += 1
        return [self._REPAIR_ISSUES[i] for i in v.issues if i in self._REPAIR_ISSUES]

    @staticmethod
    def _repair_prefix(q: Question) -> str:
        opts = " | ".join(f"{l}) {o}" for l, o in zip("ABCD", q.options))
        prev = f"stem: {' '.join(q.stem.split())[:500]} || options: {opts[:300]} || key: {q.answer_letter}"
        return f"REPAIR (previous version - {prev}). Problem: "

    @staticmethod
    def _keep(store: dict[int, Question], q: Question) -> None:
        """Remember q as the fallback for its slot unless a verified candidate is already kept."""
        cur = store.get(q.number)
        if cur is None or not cur.verified or q.verified:
            store[q.number] = q

    def _accept(self, q: Question, paper_id: str) -> None:
        self.results[q.number] = q
        self.store.reserve(f"{paper_id}:{q.number}", q.stem)
        self.save_checkpoint()
