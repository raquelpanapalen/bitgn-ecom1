"""The main ECOM agent: a Pydantic AI core (pac1 structure) where luna proposes and code decides.

Layout: build.py (agent assembly), trial.py (one trial), deps.py (per-trial state), hooks.py (guards around
model calls), tools/ (read and guarded action tools), answer/ (answer checks and format), policy/ (decision
policies in code: facts, rules, guard), catalog.py (product resolution). Exposes `run_agent` and `system_prompt`.
"""

from ecom1.agent.prompt import system_prompt
from ecom1.agent.trial import run_agent

__all__ = ["run_agent", "system_prompt"]
