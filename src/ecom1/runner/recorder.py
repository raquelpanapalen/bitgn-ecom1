"""Write every run to disk so failures can be analysed without re-running.

Layout:
    runs/<UTC timestamp>__<run_id>/
        summary.json              run metadata, scores, cost, per-trial stats
        trials/<task_id>.jsonl    agent-side event log, one JSON object per line
        trials/<task_id>.server.json  BitGN's GetTrial view after EndTrial and after SubmitRun
"""

import dataclasses
import hashlib
import json
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from bitgn.harness_pb2 import TrialState
from pydantic_ai.messages import ModelMessagesTypeAdapter, ModelResponse
from google.protobuf.json_format import MessageToDict

from ecom1.runner.pricing import cost_usd

RUNS_DIR = Path("runs")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _git_commit() -> dict:
    def git(*args: str) -> str:
        try:
            return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return ""

    return {"commit": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain", "--", "src"))}


def _jsonable(obj):
    if dataclasses.is_dataclass(obj):
        return dataclasses.asdict(obj)
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "DESCRIPTOR"):
        return MessageToDict(obj, preserving_proto_field_name=True)
    return str(obj)


class TrialRecorder:
    def __init__(self, run: "RunRecorder", task_id: str, trial_id: str, instruction: str):
        self.run = run
        self.task_id = task_id
        self.trial_id = trial_id
        self.path = run.dir / "trials" / f"{task_id}.jsonl"
        self.started = time.time()
        self.stats = {
            "task_id": task_id,
            "trial_id": trial_id,
            "steps": 0,
            "llm_calls": 0,
            "parse_failures": 0,
            "prompt_tokens": 0,
            "cached_tokens": 0,
            "completion_tokens": 0,
            "reasoning_tokens": 0,
            "cost_usd": 0.0,
            "tool_errors": 0,
            "answered": False,
            "outcome": None,
            "end_reason": None,
        }
        self.event("trial_start", instruction=instruction)

    def event(self, kind: str, **data) -> None:
        line = {"t": _now(), "kind": kind, **data}
        with self.path.open("a") as f:
            f.write(json.dumps(line, default=_jsonable, ensure_ascii=False) + "\n")

    def add_call(self, model: str, step: int, usage, finish_reason: str | None, error: str | None = None,
                 elapsed_ms: int = 0) -> None:
        """Tokens and cost of one raw OpenAI chat-completions call (baseline agent)."""
        prompt = getattr(usage, "prompt_tokens", 0) or 0
        cached = getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0
        output = getattr(usage, "completion_tokens", 0) or 0
        reasoning = getattr(getattr(usage, "completion_tokens_details", None), "reasoning_tokens", 0) or 0
        cost = cost_usd(model, prompt, cached, output) if usage else None
        self.stats["llm_calls"] += 1
        self.stats["prompt_tokens"] += prompt
        self.stats["cached_tokens"] += cached
        self.stats["completion_tokens"] += output
        self.stats["reasoning_tokens"] += reasoning
        self.stats["cost_usd"] += cost or 0.0
        self.stats["parse_failures"] += error is not None
        self.event("model_call", model=model, step=step, finish_reason=finish_reason, prompt_tokens=prompt,
                   cached_tokens=cached, output_tokens=output, reasoning_tokens=reasoning, cost_usd=cost,
                   elapsed_ms=elapsed_ms, error=error)

    def add_messages(self, model: str, messages) -> None:
        """Tokens and cost per model response, plus the full message history."""
        for i, m in enumerate(r for r in messages if isinstance(r, ModelResponse)):
            u = m.usage
            reasoning = u.output_reasoning_tokens or 0
            cost = cost_usd(model, u.input_tokens, u.cache_read_tokens, u.output_tokens)
            self.stats["llm_calls"] += 1
            self.stats["steps"] += 1
            self.stats["prompt_tokens"] += u.input_tokens
            self.stats["cached_tokens"] += u.cache_read_tokens
            self.stats["completion_tokens"] += u.output_tokens
            self.stats["reasoning_tokens"] += reasoning
            self.stats["cost_usd"] += cost or 0.0
            self.stats["parse_failures"] += m.finish_reason == "length"
            self.event("model_response", model=model, n=i + 1, finish_reason=m.finish_reason,
                       input_tokens=u.input_tokens, cache_read_tokens=u.cache_read_tokens,
                       output_tokens=u.output_tokens, reasoning_tokens=reasoning, cost_usd=cost,
                       tool_calls=[p.tool_name for p in m.tool_calls])
        self.event("messages", model=model,
                   messages=ModelMessagesTypeAdapter.dump_python(list(messages), mode="json"))

    def finish(self, end_reason: str, **data) -> None:
        """end_reason: answered | reported_now | answer_failed | exception."""
        self.stats["end_reason"] = end_reason
        self.stats["duration_sec"] = round(time.time() - self.started, 2)
        self.event("trial_end", end_reason=end_reason, stats=self.stats, **data)
        with self.run._lock:
            self.run.trials[self.task_id] = self.stats


class RunRecorder:
    def __init__(self, run_id: str, benchmark_id: str, model: str, system_prompt: str, task_filter: list[str],
                 effort: str = "medium", agent: str = "sample", label: str = ""):
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        self.dir = RUNS_DIR / f"{stamp}__{run_id}{f'__{label}' if label else ''}"
        (self.dir / "trials").mkdir(parents=True, exist_ok=True)
        self.trials: dict[str, dict] = {}
        self._lock = threading.Lock()
        self.meta = {
            "run_id": run_id,
            "benchmark_id": benchmark_id,
            "model": model,
            "effort": effort,
            "agent": agent,
            "label": label,
            "task_filter": task_filter,
            "prompt_sha256": hashlib.sha256(system_prompt.encode()).hexdigest()[:16],
            "git": _git_commit(),
            "started": _now(),
        }
        self.write_summary()

    def trial(self, task_id: str, trial_id: str, instruction: str) -> TrialRecorder:
        return TrialRecorder(self, task_id, trial_id, instruction)

    def save_server_trial(self, task_id: str, response: dict) -> None:
        (self.dir / "trials" / f"{task_id}.server.json").write_text(
            json.dumps(response, indent=2, ensure_ascii=False)
        )

    def write_summary(self, result=None) -> None:
        with self._lock:
            self._write_summary(result)

    def _write_summary(self, result=None) -> None:
        summary = {**self.meta, "updated": _now(), "trials": self.trials}
        if self.trials:
            summary["totals"] = {
                k: sum(t[k] for t in self.trials.values())
                for k in ("steps", "llm_calls", "parse_failures", "prompt_tokens", "cached_tokens",
                          "completion_tokens", "reasoning_tokens", "cost_usd", "tool_errors")
            }
            summary["totals"]["cost_usd"] = round(summary["totals"]["cost_usd"], 6)
        if result is not None:
            summary["score_available"] = result.score_available
            summary["score"] = result.score if result.score_available else None
            for t in result.trials:
                if t.task_id in self.trials:
                    self.trials[t.task_id]["score"] = t.score if t.score_available else None
                    self.trials[t.task_id]["score_detail"] = list(t.score_detail)
                    self.trials[t.task_id]["state"] = TrialState.Name(t.state)
        (self.dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=_jsonable))
