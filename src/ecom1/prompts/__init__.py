from importlib.resources import files


def load(name: str) -> str:
    return files(__package__).joinpath(name).read_text()


def system_prompt(hint: str = "") -> str:
    """The agent's instructions, plus an optional HINT from the environment."""
    return f"\n{load('system.md')}{hint}\n"
