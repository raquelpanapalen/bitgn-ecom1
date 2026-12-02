"""No runtime call may hang a trial: timeouts, one retry for reads only, and a wall-clock budget per trial."""

import pytest
from connectrpc.code import Code
from connectrpc.errors import ConnectError

from ecom1.agent.runtime import ANSWER_TIMEOUT_MS, CALL_TIMEOUT_MS, TimedRuntime


class Flaky:
    """Fails each method's first `fails` calls with `error`, then answers."""

    def __init__(self, error, fails=1):
        self.error, self.fails, self.calls = error, fails, []

    def __getattr__(self, name):
        def method(request, **kw):
            self.calls.append((name, kw.get("timeout_ms")))
            if sum(1 for n, _ in self.calls if n == name) <= self.fails:
                raise self.error
            return f"{name} ok"
        return method


def test_reads_retry_once_with_a_timeout():
    client = Flaky(ConnectError(Code.DEADLINE_EXCEEDED, "deadline"))
    assert TimedRuntime(client).read("req") == "read ok"
    assert client.calls == [("read", CALL_TIMEOUT_MS), ("read", CALL_TIMEOUT_MS)]


def test_actions_and_answers_are_never_repeated():
    client = Flaky(ConnectError(Code.DEADLINE_EXCEEDED, "deadline"))
    with pytest.raises(ConnectError):
        TimedRuntime(client).exec("checkout")
    with pytest.raises(ConnectError):
        TimedRuntime(client).answer("answer")
    assert client.calls == [("exec", CALL_TIMEOUT_MS), ("answer", ANSWER_TIMEOUT_MS)]


def test_transport_errors_become_connect_errors():
    client = Flaky(TimeoutError("read timed out"), fails=5)
    with pytest.raises(ConnectError) as info:
        TimedRuntime(client).search("req")
    assert info.value.code == Code.UNAVAILABLE and len(client.calls) == 2


def test_non_retryable_codes_fail_fast():
    client = Flaky(ConnectError(Code.NOT_FOUND, "missing"))
    with pytest.raises(ConnectError):
        TimedRuntime(client).read("req")
    assert len(client.calls) == 1


def test_trial_over_budget_stops_the_agent(monkeypatch):
    from pydantic_ai.exceptions import UsageLimitExceeded
    from ecom1.agent.deps import TrialDeps
    from tests.agent.test_agent import FakeVM, final, run
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    deps = TrialDeps(vm=FakeVM({}), task_text="t")
    deps.started -= 10_000
    with pytest.raises(UsageLimitExceeded):
        run(deps, [final("ok")])


def test_unexpected_tool_error_goes_back_to_the_model(monkeypatch):
    from ecom1.agent.deps import TrialDeps
    from ecom1.agent.tools import read as read_tools
    from tests.agent.test_agent import FakeVM, final, run
    monkeypatch.setenv("OPENAI_API_KEY", "test")

    def boom(*a, **k):
        raise ValueError("sql failed: cluster down")

    monkeypatch.setattr(read_tools, "_store_record", boom)
    deps = TrialDeps(vm=FakeVM({}), task_text="t")
    out, returned = run(deps, [[("availability", {"store": "s", "skus": ["X"]})], final("ok")])
    assert "availability failed: ValueError" in returned and out.message == "ok"
    assert deps.tool_errors == 1 and deps.checks[-1]["tool_exception"] == "availability"
