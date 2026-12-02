"""The v2 system prompt: prompts/v2.md (owned by the wayfinder session), v1.md until it exists."""

from ecom1.prompts import load


def system_prompt(hint: str = "") -> str:
    for name in ("v2.md", "v1.md"):
        try:
            return f"\n{load(name)}{hint}\n"
        except (FileNotFoundError, OSError):
            continue
    return f"\n{load('system.md')}{hint}\n"
