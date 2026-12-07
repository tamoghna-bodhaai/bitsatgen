"""Runtime configuration. Override any value through environment variables or backend/.env."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")
load_dotenv(BACKEND_DIR.parent / ".env")  # project-root .env also supported (backend/.env wins)

DATA_DIR = BACKEND_DIR / "data"
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", BACKEND_DIR / "output"))
DB_PATH = Path(os.getenv("DB_PATH", DATA_DIR / "app.db"))
BLUEPRINT_PATH = DATA_DIR / "blueprint.json"
EXEMPLARS_PATH = DATA_DIR / "exemplars.jsonl"
STATIC_DIR = Path(__file__).resolve().parent / "render" / "static"
TEMPLATE_DIR = Path(__file__).resolve().parent / "render" / "templates"

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

# Question writer. (google/gemini-3.8-flash was tried: about 8x the cost per token, over the budget for a full paper.)
WRITER_MODEL = os.getenv("WRITER_MODEL", "openai/gpt-6-luna")
# Reasoning budget for every writer call ("" leaves it to the model) and the sampling temperature for physics,
# chemistry and maths; English and LR use WRITER_TEMPERATURE_VERBAL for more varied wording.
WRITER_REASONING_EFFORT = os.getenv("WRITER_REASONING_EFFORT", "low")
WRITER_TEMPERATURE = float(os.getenv("WRITER_TEMPERATURE", "0.6"))
WRITER_TEMPERATURE_VERBAL = float(os.getenv("WRITER_TEMPERATURE_VERBAL", "0.8"))
# Physics/chemistry/maths batches with a hard slot on a harder/hardest paper think longer: at "low" the writer
# produced one-step items for hard slots (examiner rated 0 of ~85 hard slots hard on two papers).
WRITER_REASONING_EFFORT_HARD = os.getenv("WRITER_REASONING_EFFORT_HARD", "medium")
# Writer for hard physics/chemistry/maths slots on harder/hardest papers ("" = WRITER_MODEL). Hard slots are batched
# together, so only those batches pay for it.
WRITER_MODEL_HARD = os.getenv("WRITER_MODEL_HARD", "")
# Writer for the last attempts at a slot the primary keeps failing ("" = the primary model, thinking at
# WRITER_FALLBACK_EFFORT). deepseek/deepseek-v3.2 was the default until it timed out on 5 of 11 calls (~280 s each).
WRITER_FALLBACK_MODEL = os.getenv("WRITER_FALLBACK_MODEL", "")
WRITER_FALLBACK_EFFORT = os.getenv("WRITER_FALLBACK_EFFORT", "medium")
# Independent blind solver: a different model family so errors are not correlated.
VERIFIER_MODEL = os.getenv("VERIFIER_MODEL", "anthropic/claude-haiku-5.5")
VERIFIER_REASONING_EFFORT = os.getenv("VERIFIER_REASONING_EFFORT", "medium")
# Optional second blind solver for hard PCM items (its disagreement goes to the arbiter). Off by default: a single
# verifier plus an arbiter on disagreement catches key errors, and a lone veto mostly discarded correct questions.
SECOND_VERIFIER_MODEL = os.getenv("SECOND_VERIFIER_MODEL", "")

# Figure engine (writer gives a drawing brief -> coder writes matplotlib/schemdraw -> vision checker reviews the PNG).
FIGURE_CODER_MODEL = os.getenv("FIGURE_CODER_MODEL", "openai/gpt-6-luna")
FIGURE_CODER_REASONING_EFFORT = os.getenv("FIGURE_CODER_REASONING_EFFORT", "medium")
# Must accept image input.
FIGURE_CHECKER_MODEL = os.getenv("FIGURE_CHECKER_MODEL", "z-ai/glm-5.3-flash")
CHECK_FIGURES = os.getenv("CHECK_FIGURES", "1").lower() not in ("0", "false", "no")
FIGURE_MAX_TRIES = int(os.getenv("FIGURE_MAX_TRIES", "3"))
FIGURE_RUN_TIMEOUT_S = int(os.getenv("FIGURE_RUN_TIMEOUT_S", "40"))

# Budget: generation is refused / degraded past these limits (USD).
BUDGET_HARD_CAP = float(os.getenv("BUDGET_HARD_CAP", "0.38"))
# Above this spend the orchestrator stops verifying English and stops retrying.
BUDGET_SOFT_CAP = float(os.getenv("BUDGET_SOFT_CAP", "0.30"))

LLM_CONCURRENCY = int(os.getenv("LLM_CONCURRENCY", "12"))
WRITER_BATCH_SIZE = int(os.getenv("WRITER_BATCH_SIZE", "5"))
MAX_REGENERATIONS = int(os.getenv("MAX_REGENERATIONS", "2"))
# Extra attempts (fallback writer) for a slot whose best candidate is still flawed, before keeping it flagged.
EXTRA_ATTEMPTS = int(os.getenv("EXTRA_ATTEMPTS", "2"))
LLM_TIMEOUT_S = float(os.getenv("LLM_TIMEOUT_S", "150"))  # writer batches at medium reasoning can take ~90 s

# Uniqueness: Jaccard similarity (3-shingles of words + math tokens) above this is a duplicate.
DUPLICATE_THRESHOLD = float(os.getenv("DUPLICATE_THRESHOLD", "0.4"))

APP_TITLE = os.getenv("APP_TITLE", "BITSAT Practice Paper")
