# BITSAT Paper Generator

A web app that generates a unique BITSAT paper in one click: 142 questions (130 + 12 bonus) following the 2025–26 BITSAT reference papers in pattern, difficulty and format. It can also raise the difficulty.

Each paper produces 3 variants, as **two-column PDF and DOCX**:

- question paper
- answer key
- question paper with solutions

All LLM calls go through OpenRouter in a multi-agent pipeline, with a hard budget cap of **$0.38 per paper**.

## Pattern

Questions 1–130 follow the 4 reference papers in `backend/data/reference/` (2025 S1/S2, 2026 S1/S2), which have 130 questions each. The 12 bonus questions follow the official BITSAT format; the reference PDFs do not contain them.

| Q | Section | Count |
|---|---|---|
| 1–30 | Physics | 30 |
| 31–60 | Chemistry | 30 |
| 61–70 | English Proficiency | 10 |
| 71–90 | Logical Reasoning (4–5 picture items, 11–15 rule-based items built by code, 2–5 word items) | 20 |
| 91–130 | Mathematics | 40 |
| 131–142 | Bonus: 4 Physics + 4 Chemistry + 4 Mathematics | 12 |

`backend/data/blueprint.json` holds the observed topic weights, question-type mix (Match List, statements, Identify-X, para-jumbles, syllogisms…) and difficulty mix for each level.

## Agents

```
Planner (code) ──► 142 slot specs (topic, sub-topic, qtype, difficulty) from blueprint + seed; sub-topics used by the
   │               last 3 papers are avoided, descriptive sub-topics never get a numerical slot; a hard PCM slot on a
   │               harder/hardest paper gets a "link" chapter from its cluster (multi-concept item); every English
   │               slot gets a focus (grammar point, headword letter, theme)
   ├─► LR engine (code)        picture items (paper punch, cube/dice, mirror, figure series, odd figure, pattern
   │                           completion, counting) and rule-based text items (app/figures/lr_text.py, see below).
   │                           Answers correct by construction; forms used by the last 3 papers are drawn again
   └─► Section writers (LLM)   Physics / Chemistry / Maths / English / LR word items, in parallel batches of 5 (hard
          │                    PCM slots batched together). Each PCM slot is written in the form, length and voice of
          │                    its own MODEL ITEM: a real 2025/26 BITSAT question of the same topic and kind (numeric,
          │                    conceptual, statements, match, reaction, figure), never reused within a paper and
          │                    rotated across papers (Question.anchor). Explicit BITSAT standards (NCERT syllabus,
          │                    clean numbers, unambiguous); solution worked before the key; shown the questions
          │                    already used for the same sub-topic
          └─► Critic (code)    4 distinct options (also by numeric value), balanced $math$, valid SMILES,
                               no option-letter refs, item-format rules, MinHash similarity vs reference + past papers
          └─► Examiner (LLM)   different model family solves each question blind and moderates it: difficulty
                               rating, out-of-syllabus / ambiguous / messy-numbers / not-BITSAT-style findings.
                               A disagreement goes straight to a high-effort arbiter; a question it judges flawed,
                               or one out of syllabus or ambiguous, is sent back for REPAIR (same situation, the
                               problem fixed) rather than replaced. Difficulty and style findings are only recorded
                               (stats.difficulty_check, stats.quality_flags); stats.rejection_reasons records every
                               reason for a rewrite, and the jobs table in app.db the full log
Assembler ──► answer key spread evenly over A–D (option shuffling that keeps "both/none/No improvement" items
              fixed and rewrites option letters in solutions)
Renderer  ──► Chromium PDF (KaTeX) + pandoc DOCX (native Word equations, 2 columns), RDKit structures
```

Default models (current OpenRouter prices, per million tokens):

| Role | Model | Input | Output |
|---|---|---|---|
| Writer | `openai/gpt-6-luna` | $0.10 | $0.50 |
| Writer for hard PCM slots on harder/hardest papers (`WRITER_MODEL_HARD`, off by default) | the writer model | | |
| Fallback writer (last attempts at a slot) | the writer model, reasoning `medium` | | |
| Verifier / arbiter | `anthropic/claude-haiku-5.5` | $0.10 | $0.50 |

Measured cost is $0.15 (harder) to $0.21 (hardest) per paper, of which the writers are $0.08–0.12. `google/gemini-3.8-flash` was tried as the writer; it costs about 8x more per token (a full paper would exceed $1.20); its one test run was stopped early. Writer calls carry `WRITER_REASONING_EFFORT=low`; a physics/chemistry/maths batch with a hard slot on a harder or hardest paper uses `WRITER_REASONING_EFFORT_HARD=medium` (expect a few cents more per paper than the figures above). `deepseek/deepseek-v3.2` was the fallback writer until it timed out on 5 of 11 calls (about 280 s each), leaving flagged questions in the paper. An optional second blind solver (`SECOND_VERIFIER_MODEL`) is off by default. Actual spend is summed from OpenRouter's `usage.cost` and shown live in the UI. Past `BUDGET_SOFT_CAP` the pipeline stops retrying and stops verifying English. At `BUDGET_HARD_CAP` it stops making calls.

Difficulty levels:

- `reference` reproduces the reference difficulty mix.
- `harder` shifts the mix towards medium/hard (about 40–50% hard in PCM, 35% in LR) and adds multi-concept items.
- `hardest` targets the JEE Main upper band (65–75% hard in PCM, 55% in LR, no easy PCM items).

Difficulty is set when the question is written. In LR it is the complexity of the generated rule. In physics, chemistry and mathematics it comes from the level rubric and the slot's model item, an intact past-paper question re-transcribed from the reference PDFs by `scripts/reextract_reference.py`, with words cut off at the column edge restored and figures described in words by `scripts/repair_exemplars.py`, and topics re-labelled with the blueprint names by `scripts/relabel_topics.py`. A `reference` paper keeps the model item's depth. On `harder` and `hardest` a hard slot must also use its link chapter: the asked quantity needs both ideas, so the first formula a student reaches for gives only an intermediate, and the distractors are the answers of students who stop one step early. The examiner's difficulty rating is recorded in `stats.difficulty_check` to show whether it landed, but does not reject a correct question.

Logical Reasoning follows the 2025/26 composition (blueprint `reasoning.composition`): coding 2–3, series 2, analogy 1–2, classification 1–2, missing-number table 1–2, syllogism 1–2, blood relation 1, a word-order or word-formation item 1–2, an alphabet/dictionary item 0–1, one or two of mathematical operations / clock and calendar / ranking / direction / painted cubes, plus 4–5 picture items. The rule-based items are built by code from rule libraries: letter codes (reversal, half-reversal, pair swap × shift, opposite letter, alternating or positional shifts), number codes (positions, squares, sums), letter-digit substitution with reversed codes, letter/word/number analogies, 18 number-series families (interleaved series, ×k+k, square/prime differences, wrong-term and missing-term forms), letter and gap series, alphanumeric series, missing-number tables with 2- and 3-input rules, syllogisms solved on Venn models (possibility and either–or conclusions, 2- and 4-conclusion forms), blood relations computed on a family tree (pointing, chain and coded forms), and more. A worked example that could fit two rules of the library gets a second example or is drawn again, so exactly one option is defensible; distractors are the answers of near-miss rules. An easy item applies one operation and a hard one composes two. The word-knowledge items (word analogies, classification of words, logical order of words, word formation) are written by the LR writer.

The section pattern and question counts never change between levels.

## Setup

```bash
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
cp backend/.env.example backend/.env      # put your OPENROUTER_API_KEY in it
./run.sh                                   # API on :8000, web app on http://127.0.0.1:3000
```

The app has two parts:

- `backend/`: FastAPI (`app/main.py`) runs the agent pipeline, streams each run's events over SSE and serves the files.
- `frontend/`: Next.js (App Router, TypeScript, Tailwind, shadcn/ui). It forwards `/api` and `/static` to the backend (`API_URL`, default `http://127.0.0.1:8000`, in `next.config.ts`). Pages: `/` new paper, `/runs` and `/runs/[id]` (live view with the question ledger), `/papers` and `/papers/[id]` (downloads and preview). The visual language is described in `brand.md`.

`./run.sh` rebuilds the web app when its sources change. For development, `DEV=1 ./run.sh` runs both servers with hot reload.

To generate a paper from the terminal:

```bash
cd backend && ../.venv/bin/python scripts/generate.py --level harder
```

Outputs go to `backend/output/<paper_id>/`.

Tests run fully offline, using a fake LLM for the pipeline test:

```bash
cd backend && ../.venv/bin/python -m pytest -q
```

To re-ingest the reference papers (pure code, no LLM):

```bash
.venv/bin/python -I backend/scripts/ingest_reference.py backend/data/reference/*.pdf
```

## Notes

- A question that is still flawed after every retry and extra attempt (or once the soft budget cap is reached) is kept rather than left as a gap. They are listed under "Review suggested" in the UI and in `stats.unverified_numbers`.
- Reference questions serve only as form anchors and for the uniqueness index. They are never copied into a generated paper: the critic rejects a question too similar to any reference or earlier question.
