"""One trial, start to finish: luna proposes, code decides what reaches the grader.

Bootstrap the context like the sample (tree, AGENTS.MD, date, identity), let the agent solve the task with
live runtime tools, then build the answer in code (to_request) and always send one.
"""

from bitgn.vm.ecom.ecom_connect import EcomRuntimeClientSync
from bitgn.vm.ecom.ecom_pb2 import ExecRequest, ReadRequest
from connectrpc.errors import ConnectError
from pydantic_ai import UsageLimits, capture_run_messages
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.messages import TextPart, ToolCallPart, ToolReturnPart

from ecom1 import term
from ecom1.agent.v2.agent import build_agent, build_reporter
from ecom1.agent.v2.answer import Answer, to_request
from ecom1.agent.v2.deps import TrialDeps, parse_identity
from ecom1.agent.v2.prompt import system_prompt
from ecom1.agent.v2.settings import DEFAULT_EFFORT, EFFORTS, MAX_STEPS
from ecom1.agent.v2.tools.read import exec_text, render_tree
from ecom1.pricing import cost_usd
from ecom1.recorder import TrialRecorder


def _decide_module():
    try:
        from ecom1.agent.v2 import decide
        return decide
    except ImportError:
        return None


def add_decisions_cost(rec: TrialRecorder, usage: dict, model: str) -> None:
    """Decisions API calls made during the trial (input tokens only) go into the trial's cost."""
    if not usage.get("calls"):
        return
    cost = cost_usd(model, usage.get("input_tokens", 0), usage.get("cached_tokens", 0), 0) or 0.0
    rec.stats["cost_usd"] += cost
    rec.stats["prompt_tokens"] += usage.get("input_tokens", 0)
    rec.stats["cached_tokens"] += usage.get("cached_tokens", 0)
    rec.stats["decisions_calls"] = usage["calls"]
    rec.event("decisions_usage", model=model, cost_usd=cost, **usage)


def bootstrap(vm) -> tuple[str, str, str]:
    """(context text, /bin/date output, /bin/id output), as the sample shows them up front."""
    parts, date_out, id_out = [], "", ""
    for label, call in [
        ("tree -L 2 /", lambda: render_tree(vm, "/", 2)),
        ("cat /AGENTS.MD", lambda: f"cat /AGENTS.MD\n{vm.read(ReadRequest(path='/AGENTS.MD')).content}"),
        ("/bin/date", lambda: f"/bin/date\n{exec_text(vm.exec(ExecRequest(path='/bin/date')))}"),
        ("/bin/id", lambda: f"/bin/id\n{exec_text(vm.exec(ExecRequest(path='/bin/id')))}"),
    ]:
        try:
            out = call()
        except ConnectError as exc:
            out = f"{label}\n{exc.code}: {exc.message}"
        parts.append(out)
        if label == "/bin/date":
            date_out = out.split("\n", 1)[-1].strip()
        if label == "/bin/id":
            id_out = out.split("\n", 1)[-1]
    return "\n\n".join(parts), date_out, id_out


def transcript(messages) -> str:
    """Compact text of what the agent did."""
    lines = []
    for m in messages:
        for p in getattr(m, "parts", []):
            if isinstance(p, ToolCallPart):
                lines.append(f"CALL {p.tool_name} {p.args_as_json_str()[:300]}")
            elif isinstance(p, ToolReturnPart):
                lines.append(f"RESULT {str(p.content)[:600]}")
            elif isinstance(p, TextPart) and p.content.strip():
                lines.append(f"NOTE {p.content[:300]}")
    return "\n".join(lines[-80:])


def report_now(model: str, hint: str, task_text: str, messages) -> Answer:
    prompt = (f"TASK:\n{task_text}\n\nWHAT HAS BEEN DONE SO FAR:\n{transcript(messages)}\n\n"
              "Stop working. Give your final answer now, based only on what has been done.")
    return build_reporter(model, hint).run_sync(prompt).output


def solve(model: str, hint: str, prompt: str, deps: TrialDeps, rec: TrialRecorder,
          verbose: bool) -> tuple[Answer, str]:
    agent = build_agent(model, hint)
    with capture_run_messages() as messages:
        try:
            with agent.parallel_tool_call_execution_mode("sequential"):
                res = agent.run_sync(prompt, deps=deps, usage_limits=UsageLimits(request_limit=MAX_STEPS))
            rec.add_messages(model, res.all_messages())
            return res.output, "answered"
        except AgentRunError as exc:  # step limit, unrecoverable reply, retries exhausted
            rec.add_messages(model, messages)
            rec.event("agent_error", model=model, error=repr(exc))
            if verbose:
                print(f"{term.YELLOW}agent stopped ({type(exc).__name__}); reporting now{term.CLR}")
            return report_now(model, hint, deps.task_text, messages), "reported_now"


def run_agent(model: str, harness_url: str, task_text: str, rec: TrialRecorder, hint: str = "",
              verbose: bool = True, effort: str | None = None) -> None:
    vm = EcomRuntimeClientSync(harness_url)
    context, date_out, id_out = bootstrap(vm)
    identity, roles = parse_identity(id_out)
    rec.event("system_prompt", content=system_prompt(hint))
    rec.event("bootstrap", output=context)

    level = EFFORTS.index(effort or DEFAULT_EFFORT)
    deps = TrialDeps(vm=vm, task_text=task_text, identity=identity, roles=roles, today=date_out,
                     read={"/AGENTS.MD"}, base_effort=level, effort=level)
    decide = _decide_module()
    sink_var = getattr(decide, "TRIAL_USAGE", None)  # per-trial decisions usage (contextvar, set by decide.ask)
    usage = {"calls": 0, "input_tokens": 0, "cached_tokens": 0}
    token = sink_var.set(usage) if sink_var is not None else None
    try:
        ans, end_reason = solve(model, hint, f"{context}\n\nTASK:\n{task_text}", deps, rec, verbose)
    finally:
        if token is not None:
            sink_var.reset(token)
    add_decisions_cost(rec, usage, getattr(decide, "MODEL", model))

    request = to_request(ans, deps)
    rec.stats["outcome"] = ans.outcome
    rec.stats["tool_errors"] += deps.tool_errors
    if verbose:
        status = term.GREEN if ans.outcome == "OUTCOME_OK" else term.YELLOW
        print(f"{status}{ans.outcome}{term.CLR}: {request.message}\n  refs: {list(request.refs)}")
    try:
        vm.answer(request)
    except ConnectError as exc:
        return rec.finish("answer_failed", answer=ans, error=f"{exc.code}: {exc.message}")
    rec.stats["answered"] = True
    rec.finish(end_reason, answer=ans, message=request.message, refs=list(request.refs), checks=deps.checks,
               actions=deps.actions, lookups=deps.lookups)
