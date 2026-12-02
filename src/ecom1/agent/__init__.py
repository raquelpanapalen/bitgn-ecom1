"""Agent registry. Each agent module exposes `run_agent(...)` (sample.py's signature) and `system_prompt(hint)`."""

from importlib import import_module
from types import ModuleType

AGENTS = {
    "sample": "ecom1.agent.sample",   # baseline: the ECOM sample loop, unchanged
    "v1": "ecom1.agent.v1",           # improved loop (experiments)
    "sample-v1prompt": "ecom1.agent.sample_v1prompt",  # sample loop + prompts/v1.md (prompt-only)
    "v2": "ecom1.agent.v2",           # Pydantic AI agent (pac1 structure) + v1 answer checks
}


def get_agent(name: str) -> ModuleType:
    if name not in AGENTS:
        raise SystemExit(f"unknown agent {name!r}; known: {', '.join(AGENTS)}")
    return import_module(AGENTS[name])


def run_agent(*args, **kwargs):
    """Backwards-compatible entry: the sample agent."""
    return get_agent("sample").run_agent(*args, **kwargs)


__all__ = ["AGENTS", "get_agent", "run_agent"]
