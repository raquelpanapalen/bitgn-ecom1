"""Agent v2: a Pydantic AI agent in pac1's structure, carrying v1's answer checks.

Exposes `run_agent(...)` (sample.py's signature) and `system_prompt(hint)` for the agent registry.
"""

from ecom1.agent.v2.prompt import system_prompt
from ecom1.agent.v2.trial import run_agent

__all__ = ["run_agent", "system_prompt"]
