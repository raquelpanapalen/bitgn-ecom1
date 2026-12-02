"""Harness behaviour with stubbed BitGN and agent (no network)."""

import json
from types import SimpleNamespace

import pytest

from ecom1.runner import harness, recorder
from ecom1.config import Settings
from ecom1.errors import OutOfCredits, is_out_of_credits


class FakeBitGN:
    """Enough of HarnessServiceClientSync for run_benchmark; records what was called."""

    calls: list = []

    def __init__(self, url=None):
        pass

    def _log(self, name, *args):
        FakeBitGN.calls.append((name, *args))

    def status(self, req):
        return "ok"

    def get_benchmark(self, req):
        return SimpleNamespace(benchmark_id="bitgn/ecom1-dev", tasks=[], policy=0, description="stub")

    def start_run(self, req):
        return SimpleNamespace(run_id="run-stub", trial_ids=[f"tr{i}" for i in range(6)])

    def get_run(self, req):
        return SimpleNamespace(trials=[SimpleNamespace(trial_id=f"tr{i}", task_id=f"t{i:02d}") for i in range(6)])

    def start_trial(self, req):
        self._log("start_trial", req.trial_id)
        i = req.trial_id[2:]
        return SimpleNamespace(trial_id=req.trial_id, task_id=f"t{int(i):02d}", instruction="x", harness_url="u")

    def end_trial(self, req):
        self._log("end_trial", req.trial_id)
        return {}

    def submit_run(self, req):
        self._log("submit_run", req.run_id)
        raise AssertionError("submit_run must not be called on OutOfCredits")


def _agent_out_of_credits():
    def run_agent(model, url, text, trial, hint="", verbose=True, effort=None):
        trial.finish("out_of_credits", error="429")
        raise OutOfCredits("Error code: 429 - You have no credits remaining")
    return SimpleNamespace(system_prompt=lambda hint="": "p", run_agent=run_agent)


@pytest.fixture
def stubbed(monkeypatch, tmp_path):
    FakeBitGN.calls = []
    monkeypatch.setattr(harness, "HarnessServiceClientSync", FakeBitGN)
    monkeypatch.setattr(harness, "get_agent", lambda name: _agent_out_of_credits())
    monkeypatch.setattr(recorder, "RUNS_DIR", tmp_path)
    return tmp_path


SETTINGS = Settings(bitgn_url="u", bitgn_api_key="k", benchmark_id="bitgn/ecom1-dev", model_id="m", hint="",
                    effort="medium")


@pytest.mark.parametrize("jobs", [1, 3])
def test_out_of_credits_stops_run_without_submitting(stubbed, capsys, jobs):
    with pytest.raises(SystemExit) as exit_info:
        harness.run_benchmark(SETTINGS, [], jobs=jobs)
    assert exit_info.value.code == 1
    names = [c[0] for c in FakeBitGN.calls]
    assert "submit_run" not in names
    # every started trial is ended; later trials are skipped (sequential: only the first starts)
    assert names.count("start_trial") == names.count("end_trial")
    assert names.count("start_trial") < 6
    summary = json.loads(next(stubbed.glob("*/summary.json")).read_text())
    assert summary["end"] == "out_of_credits"
    assert "NOT SUBMITTED: out of credits" in capsys.readouterr().out


def test_sample_agent_raises_out_of_credits():
    from ecom1.baselines import sample

    class Boom:
        class beta:
            class chat:
                class completions:
                    @staticmethod
                    def parse(**kw):
                        raise RuntimeError("Error code: 429 - You have no credits remaining.")

    finished = []
    rec = SimpleNamespace(add_call=lambda *a, **k: None, finish=lambda reason, **k: finished.append(reason))
    with pytest.raises(OutOfCredits):
        sample._next_step(Boom, "m", [], rec, 1)
    assert finished == ["out_of_credits"]


def test_ordinary_rate_limit_is_not_out_of_credits():
    assert not is_out_of_credits(RuntimeError("Error code: 429 - Rate limit reached for requests per min"))
