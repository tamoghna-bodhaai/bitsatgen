"""SQLite persistence + MinHash uniqueness index (references + every generated paper)."""
from __future__ import annotations

import difflib
import json
import re
import sqlite3
import threading

from datasketch import MinHash, MinHashLSH

from . import config
from .models import Brand, Paper

NUM_PERM = 96
_WORD = re.compile(r"[a-z0-9]+")


_BOILERPLATE: set[str] = set()  # instruction trigrams frequent across reference papers ("choose the word ...")


_TEX_NOISE = re.compile(r"\\(?:[,;:! ]|q?quad|text|mathrm|mathbf|operatorname|displaystyle|left|right|d?frac)|[{}$]")


def _tokens(text: str) -> list[str]:
    """Words plus the content of the math (numbers, symbols), with LaTeX spacing and font commands removed, so the
    same problem written with \\, or \\ spacing, or $1.0\\,\\text{k}\\Omega$ vs $1.0\\ \\text{k}\\Omega$ compares equal."""
    return _WORD.findall(_TEX_NOISE.sub(" ", text.lower()).replace("\\", " "))


def _raw_shingles(text: str) -> set[str]:
    w = _tokens(text)
    if len(w) < 3:
        return set(w)
    return {" ".join(w[i : i + 3]) for i in range(len(w) - 2)}


def _shingles(text: str) -> set[str]:
    return _raw_shingles(text) - _BOILERPLATE


def _learn_boilerplate(stems: list[str], min_count: int = 2) -> None:
    from collections import Counter

    c = Counter(sh for st in stems for sh in _raw_shingles(st))
    _BOILERPLATE.clear()
    _BOILERPLATE.update(sh for sh, n in c.items() if n >= min_count)


_MATH_NOISE = re.compile(r"\\(?:[,;:! ]|q?quad|text|mathrm|mathbf|operatorname|displaystyle|left|right|d?frac)|[\s{}/]")


def _math(text: str) -> str:
    """The typeset maths of a stem, without spacing, braces and fraction markup."""
    return _MATH_NOISE.sub("", "".join(re.findall(r"\$([^$]*)\$", text)))


def _prose_words(text: str) -> int:
    return len(_WORD.findall(re.sub(r"\$[^$]*\$", " ", text.lower())))


def _same_problem(a: str, b: str) -> bool:
    """Confirm an LSH match. A short stem that is mostly maths ("The value of $\\int_0^1 x\\ln(1+x)\\,dx$ is") shares
    generic trigrams ("value of int", "int 0 1") with every other integral, so for it only a near-identical
    expression counts: x ln(1+x) vs x^2 ln(1/x) is a different question, x^2 ln(1/x) vs x^3 ln(1/x) is not."""
    if min(_prose_words(a), _prose_words(b)) >= 15:
        return True
    ma, mb = _math(a), _math(b)
    if len(ma) < 8 or len(mb) < 8:
        return True
    return difflib.SequenceMatcher(None, ma, mb, autojunk=False).ratio() >= 0.95


def minhash(text: str) -> MinHash:
    m = MinHash(num_perm=NUM_PERM)
    for s in _shingles(text):
        m.update(s.encode())
    return m


class Store:
    def __init__(self, path=config.DB_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS papers (
              id TEXT PRIMARY KEY, title TEXT, level TEXT, created_at TEXT, cost REAL, stats TEXT, json TEXT);
            CREATE TABLE IF NOT EXISTS fingerprints (key TEXT PRIMARY KEY, paper_id TEXT, stem TEXT);
            CREATE TABLE IF NOT EXISTS jobs (
              id TEXT PRIMARY KEY, started_at REAL, summary TEXT, request TEXT, events TEXT);
            CREATE TABLE IF NOT EXISTS brands (id TEXT PRIMARY KEY, updated_at TEXT, json TEXT);
            CREATE TABLE IF NOT EXISTS checkpoints (job_id TEXT PRIMARY KEY, json TEXT);
            """
        )
        self.lsh = MinHashLSH(threshold=config.DUPLICATE_THRESHOLD, num_perm=NUM_PERM)
        self._keys: set[str] = set()
        self._text: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        if config.EXEMPLARS_PATH.exists():
            rows = [json.loads(line) for line in config.EXEMPLARS_PATH.read_text().splitlines() if line.strip()]
            _learn_boilerplate([r["stem"] for r in rows])
            for i, row in enumerate(rows):
                if len(_shingles(row["stem"])) >= 6:
                    self._insert(f"ref:{i}", row["stem"])
        for key, stem in self._db.execute("SELECT key, stem FROM fingerprints"):
            self._insert(key, stem)

    def _insert(self, key: str, stem: str) -> None:
        if key in self._keys:
            return
        self.lsh.insert(key, minhash(stem))
        self._keys.add(key)
        self._text[key] = stem

    def is_duplicate(self, stem: str, exclude_key: str | None = None) -> str | None:
        """Return the key of a near-duplicate already indexed, if any."""
        if len(_shingles(stem)) < 6:  # very short stems (single words, series) are not comparable
            return None
        for key in self.lsh.query(minhash(stem)):
            if key == exclude_key or not _same_problem(stem, self._text.get(key, "")):
                continue
            return key
        return None

    def stem_of(self, key: str) -> str:
        return self._text.get(key, "")

    def reserve(self, key: str, stem: str) -> None:
        """Add a stem to the in-memory index (used during generation for within-paper uniqueness)."""
        if len(_shingles(stem)) >= 6:
            self._insert(key, stem)

    def save_paper(self, paper: Paper) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO papers VALUES (?,?,?,?,?,?,?)",
                (paper.id, paper.title, paper.level, paper.created_at, paper.cost_usd, json.dumps(paper.stats),
                 paper.model_dump_json()),
            )
            for q in paper.questions:
                if q.source == "llm":
                    key = f"{paper.id}:{q.number}"
                    self._db.execute("INSERT OR REPLACE INTO fingerprints VALUES (?,?,?)", (key, paper.id, q.stem))
                    self._insert(key, q.stem)
            self._db.commit()

    def _recent_questions(self, n_papers: int) -> list[dict]:
        rows = self._db.execute("SELECT json FROM papers ORDER BY created_at DESC LIMIT ?", (n_papers,)).fetchall()
        out = []
        for (raw,) in rows:
            try:
                out += json.loads(raw).get("questions", [])
            except (TypeError, ValueError):
                continue
        return out

    def recent_subtopics(self, n_papers: int = 3) -> set[tuple[str, str]]:
        """(topic, subtopic) pairs of the physics/chemistry/maths and verbal-reasoning questions in the last n papers."""
        return {("Picture items" if q.get("source") == "generator" else q["topic"], q["subtopic"])
                for q in self._recent_questions(n_papers)
                if q.get("subtopic") and q.get("section") in ("physics", "chemistry", "mathematics", "reasoning")}

    def recent_anchors(self, n_papers: int = 3) -> set[str]:
        """Real-paper questions the last n papers used as form anchors; the writer prefers other ones."""
        return {q["anchor"] for q in self._recent_questions(n_papers) if q.get("anchor")}

    def past_stems(self, n_papers: int = 8) -> dict[tuple[str, str], list[str]]:
        """Stems of earlier questions by (topic, subtopic), newest first: the writer is told not to repeat them."""
        out: dict[tuple[str, str], list[str]] = {}
        for q in self._recent_questions(n_papers):
            if q.get("source") == "llm" and q.get("subtopic"):
                out.setdefault((q["topic"], q["subtopic"]), []).append(q["stem"])
        return out

    # ------------------------------------------------------------------ jobs (generation runs and their logs)
    def save_job(self, jid: str, started_at: float, summary: dict, request: str, events: list[dict] | None) -> None:
        with self._lock:
            if events is None:
                self._db.execute("UPDATE jobs SET summary=? WHERE id=?", (json.dumps(summary), jid))
            else:
                self._db.execute("INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,?)",
                                 (jid, started_at, json.dumps(summary), request, json.dumps(events)))
            self._db.commit()

    def list_jobs(self, limit: int = 50) -> list[tuple[dict, str]]:
        rows = self._db.execute("SELECT summary, request FROM jobs ORDER BY started_at DESC LIMIT ?", (limit,))
        return [(json.loads(s), r) for s, r in rows]

    def job_events(self, jid: str) -> list[dict]:
        row = self._db.execute("SELECT events FROM jobs WHERE id=?", (jid,)).fetchone()
        return json.loads(row[0]) if row and row[0] else []

    def delete_job(self, jid: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM jobs WHERE id=?", (jid,))
            self._db.execute("DELETE FROM checkpoints WHERE job_id=?", (jid,))
            self._db.commit()

    # A run's plan and accepted questions, so a run cut short (server restart, error, stop) resumes where it was.
    def save_checkpoint(self, jid: str, state: dict) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO checkpoints VALUES (?,?)", (jid, json.dumps(state)))
            self._db.commit()

    def get_checkpoint(self, jid: str) -> dict | None:
        row = self._db.execute("SELECT json FROM checkpoints WHERE job_id=?", (jid,)).fetchone()
        return json.loads(row[0]) if row else None

    def delete_checkpoint(self, jid: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM checkpoints WHERE job_id=?", (jid,))
            self._db.commit()

    def list_papers(self) -> list[dict]:
        rows = self._db.execute(
            "SELECT id, title, level, created_at, cost, stats FROM papers ORDER BY created_at DESC LIMIT 100"
        ).fetchall()
        return [dict(id=r[0], title=r[1], level=r[2], created_at=r[3], cost_usd=r[4], stats=json.loads(r[5] or "{}"))
                for r in rows]

    def get_paper(self, pid: str) -> Paper | None:
        row = self._db.execute("SELECT json FROM papers WHERE id=?", (pid,)).fetchone()
        return Paper.model_validate_json(row[0]) if row else None

    # ------------------------------------------------------------------ institute brands
    def list_brands(self) -> list[Brand]:
        rows = self._db.execute("SELECT json FROM brands ORDER BY updated_at DESC").fetchall()
        return [Brand.model_validate_json(r[0]) for r in rows]

    def get_brand(self, bid: str) -> Brand | None:
        row = self._db.execute("SELECT json FROM brands WHERE id=?", (bid,)).fetchone()
        return Brand.model_validate_json(row[0]) if row else None

    def save_brand(self, brand: Brand) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO brands VALUES (?,?,?)",
                             (brand.id, brand.updated_at, brand.model_dump_json()))
            self._db.commit()

    def delete_brand(self, bid: str) -> bool:
        with self._lock:
            n = self._db.execute("DELETE FROM brands WHERE id=?", (bid,)).rowcount
            self._db.commit()
        return n > 0
