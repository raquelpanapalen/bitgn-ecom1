"""Prompt-only experiments: the unchanged sample loop with a prompts/ file (isolates a prompt's effect from loop code).

PROMPT_FILE picks the file (default agent.md); the run summary records the prompt's sha256.
"""

import os

from ecom1.baselines import sample
from ecom1.prompts import load

PROMPT = os.getenv("PROMPT_FILE", "agent.md")


def system_prompt(hint: str = "") -> str:
    return f"\n{load(PROMPT)}{hint}\n"


sample.system_prompt = system_prompt  # one agent per process run, so patching the sample's prompt is safe here
run_agent = sample.run_agent
