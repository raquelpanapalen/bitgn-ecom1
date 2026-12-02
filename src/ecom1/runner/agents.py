"""Agent registry: which agent a run plays. Each entry exposes `run_agent(...)` and `system_prompt(hint)`."""

from importlib import import_module
from types import ModuleType

AGENTS = {
    "main": "ecom1.agent",                      # the agent we improve: Pydantic AI core, code decides
    "sample": "ecom1.baselines.sample",         # baseline: the ECOM sample loop, unchanged
    "prompt-only": "ecom1.baselines.prompt_only",  # sample loop + a prompts/ file (PROMPT_FILE)
}
ALIASES = {"v2": "main", "sample-v1prompt": "prompt-only"}  # names used in earlier runs and the experiment log
DEFAULT_AGENT = "main"


def get_agent(name: str) -> ModuleType:
    name = ALIASES.get(name, name)
    if name not in AGENTS:
        raise SystemExit(f"unknown agent {name!r}; known: {', '.join(AGENTS)}")
    return import_module(AGENTS[name])
