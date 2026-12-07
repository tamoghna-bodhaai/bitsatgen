"""Minimal async OpenRouter client with JSON parsing, retries and exact cost accounting."""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field

import httpx

from .. import config


class BudgetExceeded(RuntimeError):
    pass


class LLMError(RuntimeError):
    pass


@dataclass
class CostLedger:
    """Sums the real per-call cost OpenRouter reports in `usage.cost`."""

    hard_cap: float = config.BUDGET_HARD_CAP
    total: float = 0.0
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    by_agent: dict[str, float] = field(default_factory=dict)

    def add(self, agent: str, usage: dict) -> float:
        cost = float(usage.get("cost") or 0.0)
        self.total += cost
        self.calls += 1
        self.prompt_tokens += int(usage.get("prompt_tokens") or 0)
        self.completion_tokens += int(usage.get("completion_tokens") or 0)
        self.by_agent[agent] = self.by_agent.get(agent, 0.0) + cost
        return cost

    def check(self) -> None:
        if self.total >= self.hard_cap:
            raise BudgetExceeded(f"budget cap ${self.hard_cap:.2f} reached (spent ${self.total:.4f})")

    def summary(self) -> dict:
        return {
            "total_usd": round(self.total, 5),
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "by_agent": {k: round(v, 5) for k, v in self.by_agent.items()},
        }


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)

# LaTeX commands whose first letter collides with a JSON escape (\b \f \n \r \t). A model that writes
# "\frac" with a single backslash produces *valid* JSON (form feed + "rac"), so fix these before parsing.
_LATEX_ESC = re.compile(
    r"(?<!\\)\\(?=(?:frac|dfrac|tfrac|beta|bar|binom|big|Big|bigg|Bigg|boldsymbol|bot|bullet|backslash|"
    r"forall|flat|theta|Theta|times|tau|tan|tanh|text|textbf|textit|textrm|top|to|triangle|therefore|tilde|"
    r"nu|neq|ne|nabla|not|newline|ni|nonumber|rho|right|Right|rightarrow|Rightarrow|rangle|rm|rceil|rfloor|"
    r"rbrace|root)(?![a-zA-Z]))"
)


def _fix_latex_escapes(text: str) -> str:
    return _LATEX_ESC.sub(r"\\\\", text)


def parse_json(text: str):
    """Parse a model reply into JSON, tolerating code fences and stray prose around the object."""
    text = _fix_latex_escapes(text.strip())
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    stripped = _FENCE.sub("", text).strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass
    start, end = stripped.find("{"), stripped.rfind("}")
    if start != -1 and end > start:
        candidate = stripped[start : end + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            # Models sometimes emit single backslashes in LaTeX (\frac) inside JSON strings.
            fixed = re.sub(r'(?<!\\)\\(?!["\\/bfnrtu])', r"\\\\", candidate)
            return json.loads(fixed)
    raise LLMError("reply was not JSON")


class OpenRouterClient:
    def __init__(self, ledger: CostLedger, api_key: str | None = None, concurrency: int | None = None):
        self.ledger = ledger
        self.api_key = api_key or config.OPENROUTER_API_KEY
        if not self.api_key:
            raise LLMError("OPENROUTER_API_KEY is not set (backend/.env)")
        self._sem = asyncio.Semaphore(concurrency or config.LLM_CONCURRENCY)
        # Pause gate: cleared while the job is paused. Calls already in flight finish; new calls (and retries) wait.
        self.gate = asyncio.Event()
        self.gate.set()
        self._http = httpx.AsyncClient(
            base_url=config.OPENROUTER_BASE_URL,
            timeout=httpx.Timeout(config.LLM_TIMEOUT_S, connect=20),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "X-Title": "bitsatgen",
            },
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def chat_json(
        self,
        *,
        agent: str,
        model: str,
        system: str,
        user: str | list[dict],
        max_tokens: int = 6000,
        temperature: float = 0.7,
        reasoning_effort: str | None = None,
        retries: int = 2,
        schema: dict | None = None,
        required: tuple[str, ...] = (),
    ) -> dict:
        """Call a model and return its reply parsed as a JSON object.

        `user` is a string, or a list of OpenAI-style content parts (text / image_url) for vision models."""
        body: dict = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "response_format": (
                {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": schema}}
                if schema else {"type": "json_object"}
            ),
            "usage": {"include": True},
        }
        if reasoning_effort:
            body["reasoning"] = {"effort": reasoning_effort, "exclude": True}

        last_err: Exception | None = None
        for attempt in range(retries + 1):
            await self.gate.wait()
            self.ledger.check()
            try:
                async with self._sem:
                    await self.gate.wait()  # paused while queued for a slot
                    # httpx timeouts are per read; a provider trickling bytes could stall forever without this cap.
                    resp = await asyncio.wait_for(self._http.post("/chat/completions", json=body),
                                                  timeout=config.LLM_TIMEOUT_S)
                if resp.status_code in (408, 429, 500, 502, 503, 504):
                    raise LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                if resp.status_code >= 400:
                    # Non-retryable (bad model id, auth, ...): fail fast with the message.
                    raise LLMError(f"HTTP {resp.status_code}: {resp.text[:300]}")
                data = resp.json()
                if "error" in data:
                    raise LLMError(str(data["error"])[:300])
                self.ledger.add(agent, data.get("usage") or {})
                content = data["choices"][0]["message"].get("content") or ""
                parsed = parse_json(content)
                if not isinstance(parsed, dict):
                    raise LLMError("reply JSON is not an object")
                missing = [k for k in required if k not in parsed]
                if missing:  # some models occasionally answer "{}" - retry rather than accept it
                    raise LLMError(f"reply missing {missing}")
                return parsed
            except BudgetExceeded:
                raise
            except (httpx.HTTPError, LLMError, json.JSONDecodeError, KeyError, IndexError, asyncio.TimeoutError) as e:
                last_err = e
                if isinstance(e, LLMError) and str(e).startswith(("HTTP 400", "HTTP 401", "HTTP 402", "HTTP 403", "HTTP 404")):
                    break
                await asyncio.sleep(1.5 * (attempt + 1))
        raise LLMError(f"{agent}: {last_err}")
