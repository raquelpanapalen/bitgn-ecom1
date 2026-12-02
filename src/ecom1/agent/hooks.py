"""Hooks around every model request and tool call: step warning, effort ladder, runtime errors, credits."""

import dataclasses
import time

from connectrpc.errors import ConnectError
from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.capabilities import Hooks
from pydantic_ai.exceptions import ModelHTTPError, ToolFailed, UsageLimitExceeded

from ecom1.agent.deps import TrialDeps
from ecom1.agent.settings import EFFORTS, MAX_STEPS, TRIAL_BUDGET_S, WARN_BUDGET_SHARE, WARN_STEPS_LEFT
from ecom1.errors import OutOfCredits, is_out_of_credits

CAP_RETRY = "Your reply hit the output limit. Think less and reply again, briefly."


def _lower_effort(deps: TrialDeps) -> None:
    deps.effort = min(deps.effort + 1, len(EFFORTS) - 1)


def guard_hooks() -> Hooks:
    hooks = Hooks()

    @hooks.on.before_model_request
    async def time_left(ctx: RunContext[TrialDeps], request_context):
        """Stop a trial that has used its wall-clock budget (the trial then reports what it has); warn once before."""
        elapsed = time.monotonic() - ctx.deps.started
        if elapsed > TRIAL_BUDGET_S:
            raise UsageLimitExceeded(f"trial wall-clock budget of {TRIAL_BUDGET_S} s used ({elapsed:.0f} s)")
        if not ctx.deps.time_warned and elapsed > WARN_BUDGET_SHARE * TRIAL_BUDGET_S:
            ctx.deps.time_warned = True
            ctx.enqueue("Time is nearly up: finish now and give your final answer.")
        return request_context

    @hooks.on.before_model_request
    async def steps_left(ctx: RunContext[TrialDeps], request_context):
        """Warn once, a few steps before the request limit."""
        if not ctx.deps.warned and ctx.usage.requests >= MAX_STEPS - WARN_STEPS_LEFT:
            ctx.deps.warned = True
            ctx.enqueue(f"Only {WARN_STEPS_LEFT} steps left: finish now and give your final answer.")
        return request_context

    @hooks.on.prepare_model_request
    async def reasoning_effort(ctx: RunContext[TrialDeps], request_context):
        settings = dict(request_context.model_settings or {})
        settings["openai_reasoning_effort"] = EFFORTS[ctx.deps.effort]
        return dataclasses.replace(request_context, model_settings=settings)

    @hooks.on.after_model_request
    async def output_cap(ctx: RunContext[TrialDeps], *, request_context, response):
        """A capped reply is a runaway: retry with less reasoning."""
        if response.finish_reason == "length":
            _lower_effort(ctx.deps)
            raise ModelRetry(CAP_RETRY)
        ctx.deps.effort = ctx.deps.base_effort
        return response

    @hooks.on.model_request_error
    async def request_errors(ctx: RunContext[TrialDeps], *, request_context, error):
        """No credits stops the run; an output cap reported as HTTP 400 lowers the effort."""
        if is_out_of_credits(error) or is_out_of_credits(getattr(error, "body", "") or ""):
            raise OutOfCredits(str(error)[:300]) from error
        if isinstance(error, ModelHTTPError) and error.status_code == 400 and (
            "max_tokens" in str(error.body) or "output limit" in str(error.body)
        ):
            _lower_effort(ctx.deps)
            raise ModelRetry(CAP_RETRY)
        raise error

    @hooks.on.tool_execute_error
    async def runtime_errors(ctx: RunContext[TrialDeps], *, call, tool_def, args, error):
        """A runtime error goes back to the model without using retry budget."""
        if isinstance(error, ConnectError):
            ctx.deps.tool_errors += 1
            raise ToolFailed(f"{error.code}: {error.message}")
        raise error

    return hooks
