"""The ECOM runtime client with timeouts: no runtime call may hang a trial.

E6 showed runtime calls (read/tree/search) hanging ~91 min until the server gave up: the generated client sets no
timeout. Every call here has a client timeout; transport errors become ConnectError (which the hooks turn into a
failed tool call the model can route around). Only idempotent reads are retried once: an action, write, delete or
answer that timed out may have taken effect, so repeating it could act twice.
"""

from bitgn.vm.ecom.ecom_connect import EcomRuntimeClientSync
from connectrpc.code import Code
from connectrpc.errors import ConnectError

CALL_TIMEOUT_MS = 25_000      # one runtime call; healthy calls take well under a second
ANSWER_TIMEOUT_MS = 60_000    # submitting the answer
RETRYABLE = {"read", "list", "tree", "find", "search", "stat"}
RETRY_CODES = {Code.DEADLINE_EXCEEDED, Code.UNAVAILABLE}


class TimedRuntime:
    """Drop-in for EcomRuntimeClientSync: same methods, each with a timeout (and one retry for reads)."""

    def __init__(self, client, timeout_ms: int = CALL_TIMEOUT_MS):
        self._client, self._timeout_ms = client, timeout_ms

    @classmethod
    def connect(cls, harness_url: str) -> "TimedRuntime":
        return cls(EcomRuntimeClientSync(harness_url, timeout_ms=CALL_TIMEOUT_MS))

    def __getattr__(self, name: str):
        method = getattr(self._client, name)
        if not callable(method):
            return method
        timeout = ANSWER_TIMEOUT_MS if name == "answer" else self._timeout_ms
        tries = 2 if name in RETRYABLE else 1

        def call(request, **kw):
            kw.setdefault("timeout_ms", timeout)
            for attempt in range(tries):
                try:
                    return method(request, **kw)
                except ConnectError as exc:
                    if exc.code not in RETRY_CODES or attempt == tries - 1:
                        raise
                except Exception as exc:  # transport errors (timeouts, resets) from the HTTP layer
                    if attempt == tries - 1:
                        raise ConnectError(Code.UNAVAILABLE, f"runtime call {name} failed: {exc!r}"[:300]) from exc
        return call
