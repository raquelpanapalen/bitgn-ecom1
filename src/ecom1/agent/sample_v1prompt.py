"""Prompt-only experiment: the unchanged sample loop with prompts/v1.md (isolates the prompt's effect from v1.py's)."""

from ecom1.agent import sample
from ecom1.prompts import load


def system_prompt(hint: str = "") -> str:
    return f"\n{load('v1.md')}{hint}\n"


sample.system_prompt = system_prompt  # one agent per process run, so patching the sample's prompt is safe here
run_agent = sample.run_agent
