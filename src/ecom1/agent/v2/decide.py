"""Classification through the luna decisions API (not the agent loop): fast, cheap, input tokens only.

`ask()` sends one input and several questions in one call and returns {name: answer}: a choice value, or a predicate's
probability. Usage is accumulated in USAGE so callers can account for cost.
"""

import contextvars
import threading

from openai import OpenAI

from ecom1.errors import is_out_of_credits, OutOfCredits

MODEL = "gpt-6-luna"
USAGE = {"calls": 0, "input_tokens": 0, "cached_tokens": 0}
_lock = threading.Lock()
TRIAL_USAGE: contextvars.ContextVar[dict | None] = contextvars.ContextVar("TRIAL_USAGE", default=None)
_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(timeout=60, max_retries=2)
    return _client


def predicate(name: str, instructions: str) -> dict:
    return {"type": "predicate", "name": name, "instructions": instructions}


def choice(name: str, instructions: str, choices: list[tuple[str, str]]) -> dict:
    return {"type": "choice", "name": name, "instructions": instructions,
            "choices": [{"value": v, "description": d} if d else {"value": v} for v, d in choices]}


def ask(input_text: str, questions: list[dict]) -> dict:
    """{name: choice value | predicate probability}; refusals map to None."""
    try:
        resp = _get_client().decisions.create(model=MODEL, input=input_text, questions=questions)
    except Exception as exc:
        if is_out_of_credits(exc):
            raise OutOfCredits(str(exc)) from exc
        raise
    cached = getattr(resp.usage.input_tokens_details, "cached_tokens", 0) or 0
    with _lock:
        for sink in (USAGE, TRIAL_USAGE.get()):
            if sink is not None:
                sink["calls"] = sink.get("calls", 0) + 1
                sink["input_tokens"] = sink.get("input_tokens", 0) + resp.usage.input_tokens
                sink["cached_tokens"] = sink.get("cached_tokens", 0) + cached
    out = {}
    for q, a in zip(questions, resp.answers):
        kind = getattr(a, "type", None)
        out[q["name"]] = a.choice if kind == "choice" else a.probability if kind == "predicate" else \
            a.score if kind == "score" else None
    return out
