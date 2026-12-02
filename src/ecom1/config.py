"""Runtime settings, read from the environment (and a local .env if present)."""

import os
from dataclasses import dataclass
from pathlib import Path

from ecom1.agent.settings import DEFAULT_EFFORT, DEFAULT_MODEL
from ecom1.runner.agents import DEFAULT_AGENT

DEV_BENCHMARK = "bitgn/ecom1-dev"
PROD_BENCHMARK = "bitgn/ecom1-prod"


def load_dotenv(path: Path = Path(".env")) -> None:
    """Minimal .env loader: KEY=VALUE lines; real env vars take precedence."""
    if not path.is_file():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


@dataclass(frozen=True)
class Settings:
    bitgn_url: str
    bitgn_api_key: str
    benchmark_id: str
    model_id: str
    hint: str
    effort: str
    agent: str = DEFAULT_AGENT
    label: str = ""


def get_settings(*, prod: bool = False, model: str | None = None, effort: str | None = None,
                 agent: str | None = None, label: str = "") -> Settings:
    load_dotenv()
    benchmark = PROD_BENCHMARK if prod else (
        os.getenv("BENCH_ID") or os.getenv("BENCHMARK_ID") or DEV_BENCHMARK
    )
    return Settings(
        bitgn_url=os.getenv("BITGN_HOST") or "https://api.bitgn.com",
        bitgn_api_key=os.getenv("BITGN_API_KEY") or "",
        benchmark_id=benchmark,
        model_id=model or os.getenv("MODEL_ID") or DEFAULT_MODEL,
        hint=os.getenv("HINT", ""),
        effort=effort or os.getenv("REASONING_EFFORT") or DEFAULT_EFFORT,
        agent=agent or os.getenv("AGENT") or DEFAULT_AGENT,
        label=label,
    )
