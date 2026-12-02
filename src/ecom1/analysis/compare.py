"""Compare recorded runs: totals, and per-task scores for DEV runs (PROD stays totals-only: held out)."""

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from ecom1.runner.recorder import RUNS_DIR


def _load(ref: str) -> tuple[Path, dict]:
    path = Path(ref)
    if not path.is_dir():
        matches = sorted(d for d in RUNS_DIR.iterdir() if d.is_dir() and ref in d.name)
        if len(matches) != 1:
            raise SystemExit(f"{ref!r}: {len(matches)} matching run dirs")
        path = matches[0]
    return path, json.loads((path / "summary.json").read_text())


def _score(t: dict) -> float:
    return t.get("score") or 0.0


def compare(refs: list[str], tasks: bool = True) -> None:
    runs = [_load(r) for r in refs]
    print("| run | agent | label | bench | score | points | cost | wall | s/trial | ended |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for path, s in runs:
        trials = s.get("trials", {})
        ended = Counter(t.get("end_reason") for t in trials.values())
        pts = sum(_score(t) for t in trials.values())
        score = s.get("score")
        try:
            wall = (datetime.fromisoformat(s["updated"]) - datetime.fromisoformat(s["started"])).total_seconds()
        except (KeyError, ValueError):
            wall = 0.0
        per = sum(t.get("duration_sec", 0) for t in trials.values()) / max(len(trials), 1)
        print(f"| {s['run_id'][-8:]} | {s.get('agent', 'sample')} | {s.get('label', '')} | "
              f"{s['benchmark_id'].split('-')[-1]} | {'-' if score is None else f'{score:.1%}'} | "
              f"{pts:.1f}/{len(trials)} | ${s.get('totals', {}).get('cost_usd', 0):.3f} | "
              f"{wall / 60:.1f}m | {per:.0f}s | "
              f"{', '.join(f'{k} {v}' for k, v in ended.most_common())} |")
    dev = [(p, s) for p, s in runs if not s["benchmark_id"].endswith("prod")]
    if not tasks or not dev:
        return
    ids = sorted({k for _, s in dev for k in s["trials"]})
    print("\n| task | " + " | ".join(s["run_id"][-6:] for _, s in dev) + " |")
    print("|---|" + "---|" * len(dev))
    for k in ids:
        cells = [s["trials"].get(k) for _, s in dev]
        vals = [None if c is None else _score(c) for c in cells]
        if all(v == 1.0 for v in vals if v is not None):
            continue  # only show tasks that are not perfect everywhere
        print(f"| {k} | " + " | ".join("" if v is None else f"{v:.2f}" for v in vals) + " |")
