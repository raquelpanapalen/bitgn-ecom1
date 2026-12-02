"""The main agent's system prompt: prompts/agent.md."""

from ecom1.prompts import load


def system_prompt(hint: str = "") -> str:
    return f"\n{load('agent.md')}{hint}\n"
