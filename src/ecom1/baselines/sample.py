"""Baseline agent: the bitgn/sample-agents ecom-py loop, recorded.

Kept behaviourally identical to the sample (same tools, schema, prompt, bootstrap
calls and 30-step loop) so baseline runs measure the sample, not us. Operational
changes only: reply cap with one retry on an unparseable reply, request timeout, a run-stopping
OutOfCredits on a no-credits 429, and every call, tool result and answer written to the run record.
"""

import json
import shlex
import time
from typing import Annotated, List, Literal, Union

from annotated_types import Ge, Le, MaxLen, MinLen
from bitgn.vm.ecom.ecom_connect import EcomRuntimeClientSync
from bitgn.vm.ecom.ecom_pb2 import (
    AnswerRequest,
    DeleteRequest,
    ExecRequest,
    FindRequest,
    ListRequest,
    NodeKind,
    Outcome,
    ReadRequest,
    SearchRequest,
    StatRequest,
    TreeRequest,
    WriteRequest,
)
from connectrpc.errors import ConnectError
from google.protobuf.json_format import MessageToDict
from openai import OpenAI
from pydantic import BaseModel, Field

from ecom1 import term
from ecom1.errors import OutOfCredits, is_out_of_credits
from ecom1.baselines.settings import MAX_OUTPUT_TOKENS, MAX_STEPS, REQUEST_TIMEOUT_S
from ecom1.prompts import system_prompt  # noqa: F401  (re-exported: the agent's prompt)
from ecom1.runner.recorder import TrialRecorder


class ReportTaskCompletion(BaseModel):
    tool: Literal["report_completion"]
    completed_steps_laconic: List[str]
    message: str
    grounding_refs: List[str] = Field(default_factory=list)
    outcome: Literal[
        "OUTCOME_OK",
        "OUTCOME_DENIED_SECURITY",
        "OUTCOME_NONE_CLARIFICATION",
        "OUTCOME_NONE_UNSUPPORTED",
        "OUTCOME_ERR_INTERNAL",
    ]


class Req_Tree(BaseModel):
    tool: Literal["tree"]
    level: int = Field(2, description="max tree depth, 0 means unlimited")
    root: str = Field("", description="tree root, empty means repository root")


class Req_Find(BaseModel):
    tool: Literal["find"]
    name: str
    root: str = "/"
    kind: Literal["all", "files", "dirs"] = "all"
    limit: Annotated[int, Ge(1), Le(20)] = 10


class Req_Search(BaseModel):
    tool: Literal["search"]
    pattern: str
    limit: Annotated[int, Ge(1), Le(20)] = 10
    root: str = "/"


class Req_List(BaseModel):
    tool: Literal["list"]
    path: str = "/"


class Req_Read(BaseModel):
    tool: Literal["read"]
    path: str
    number: bool = Field(False, description="return 1-based line numbers")
    start_line: Annotated[int, Ge(0)] = Field(0, description="1-based inclusive line; 0 means from the first line")
    end_line: Annotated[int, Ge(0)] = Field(0, description="1-based inclusive line; 0 means through the last line")


class Req_Write(BaseModel):
    tool: Literal["write"]
    path: str
    content: str


class Req_Delete(BaseModel):
    tool: Literal["delete"]
    path: str


class Req_Stat(BaseModel):
    tool: Literal["stat"]
    path: str


class Req_Exec(BaseModel):
    tool: Literal["exec"]
    path: str
    args: List[str] = Field(default_factory=list)
    stdin: str = ""


class NextStep(BaseModel):
    current_state: str
    plan_remaining_steps_brief: Annotated[List[str], MinLen(1), MaxLen(5)] = Field(
        ..., description="briefly explain the next useful steps")
    task_completed: bool
    function: Union[
        ReportTaskCompletion, Req_Tree, Req_Find, Req_Search, Req_List, Req_Read,
        Req_Write, Req_Delete, Req_Stat, Req_Exec,
    ] = Field(..., description="execute the first remaining step")


OUTCOME_BY_NAME = {name: Outcome.Value(name) for name in (
    "OUTCOME_OK", "OUTCOME_DENIED_SECURITY", "OUTCOME_NONE_CLARIFICATION",
    "OUTCOME_NONE_UNSUPPORTED", "OUTCOME_ERR_INTERNAL")}


# --- shell-shaped rendering of runtime results (as in the sample) -------------

def _tree_lines(entry, prefix: str = "", is_last: bool = True) -> list[str]:
    lines = [f"{prefix}{'`-- ' if is_last else '|-- '}{entry.name}"]
    child_prefix = f"{prefix}{'    ' if is_last else '|   '}"
    kids = list(entry.children)
    for i, child in enumerate(kids):
        lines.extend(_tree_lines(child, child_prefix, i == len(kids) - 1))
    return lines


def _truncated(result, body: str, hint: str) -> str:
    if not getattr(result, "truncated", False):
        return body
    marker = f"[TRUNCATED: {hint}]"
    return f"{body}\n{marker}" if body else marker


def format_result(cmd: BaseModel, result) -> str:
    if result is None:
        return "{}"
    if isinstance(cmd, Req_Tree):
        root = result.root
        if not root.name:
            body = "."
        else:
            kids = list(root.children)
            body = "\n".join([root.name] + [l for i, c in enumerate(kids) for l in _tree_lines(c, "", i == len(kids) - 1)])
        body = _truncated(result, body, "tree output hit a limit; use a narrower root or search for a specific term")
        return f"tree{f' -L {cmd.level}' if cmd.level > 0 else ''} {cmd.root or '/'}\n{body}"
    if isinstance(cmd, Req_List):
        body = "\n".join(f"{e.name}/" if e.kind == NodeKind.NODE_KIND_DIR else e.name for e in result.entries) or "."
        return f"ls {cmd.path}\n{body}"
    if isinstance(cmd, Req_Read):
        if cmd.start_line > 0 or cmd.end_line > 0:
            command = f"sed -n '{cmd.start_line or 1},{cmd.end_line or '$'}p' {cmd.path}"
        else:
            command = f"cat -n {cmd.path}" if cmd.number else f"cat {cmd.path}"
        body = _truncated(result, result.content, "file output hit a limit; use start_line/end_line to read a smaller range")
        return f"{command}\n{body}"
    if isinstance(cmd, Req_Search):
        body = "\n".join(f"{m.path}:{m.line}:{m.line_text}" for m in result.matches)
        body = _truncated(result, body, "search hit limit reached; narrow the pattern/root or raise the limit")
        return f"rg -n --no-heading -e {shlex.quote(cmd.pattern)} {shlex.quote(cmd.root or '/')}\n{body}"
    if isinstance(cmd, Req_Exec):
        command = f"{shlex.quote(cmd.path)} {' '.join(shlex.quote(a) for a in cmd.args)}".strip()
        if cmd.stdin:
            label = "SQL" if cmd.path == "/bin/sql" else "STDIN"
            command = f"{command} <<'{label}'\n{cmd.stdin.rstrip()}\n{label}"
        parts = [result.stdout.rstrip()] if result.stdout else []
        if result.stderr:
            parts.append(f"stderr:\n{result.stderr.rstrip()}")
        if result.exit_code:
            parts.append(f"[exit {result.exit_code}]")
        return f"{command}\n{chr(10).join(parts) or '.'}"
    return json.dumps(MessageToDict(result), indent=2)


def dispatch(vm: EcomRuntimeClientSync, cmd: BaseModel):
    if isinstance(cmd, Req_Tree):
        return vm.tree(TreeRequest(root=cmd.root, level=cmd.level))
    if isinstance(cmd, Req_Find):
        kind = {"all": NodeKind.NODE_KIND_UNSPECIFIED, "files": NodeKind.NODE_KIND_FILE,
                "dirs": NodeKind.NODE_KIND_DIR}[cmd.kind]
        return vm.find(FindRequest(root=cmd.root, name=cmd.name, kind=kind, limit=cmd.limit))
    if isinstance(cmd, Req_Search):
        return vm.search(SearchRequest(root=cmd.root, pattern=cmd.pattern, limit=cmd.limit))
    if isinstance(cmd, Req_List):
        return vm.list(ListRequest(path=cmd.path))
    if isinstance(cmd, Req_Read):
        return vm.read(ReadRequest(path=cmd.path, number=cmd.number, start_line=cmd.start_line, end_line=cmd.end_line))
    if isinstance(cmd, Req_Write):
        return vm.write(WriteRequest(path=cmd.path, content=cmd.content))
    if isinstance(cmd, Req_Delete):
        return vm.delete(DeleteRequest(path=cmd.path))
    if isinstance(cmd, Req_Stat):
        return vm.stat(StatRequest(path=cmd.path))
    if isinstance(cmd, Req_Exec):
        return vm.exec(ExecRequest(path=cmd.path, args=cmd.args, stdin=cmd.stdin))
    if isinstance(cmd, ReportTaskCompletion):
        return vm.answer(AnswerRequest(message=cmd.message, outcome=OUTCOME_BY_NAME[cmd.outcome],
                                       refs=cmd.grounding_refs))
    raise ValueError(f"Unknown command: {cmd}")


def _next_step(client: OpenAI, model: str, log: list, rec: TrialRecorder, step: int) -> NextStep | None:
    """One model step; one retry when the reply can't be parsed (e.g. hit the output cap)."""
    for attempt in range(2):
        started = time.time()
        try:
            resp = client.beta.chat.completions.parse(
                model=model, response_format=NextStep, messages=log, max_completion_tokens=MAX_OUTPUT_TOKENS)
        except Exception as exc:  # length cap raises LengthFinishReasonError; 400s at the cap too
            rec.add_call(model, step, getattr(exc, "completion", None) and exc.completion.usage, "error",
                         error=repr(exc)[:500], elapsed_ms=int((time.time() - started) * 1000))
            if is_out_of_credits(exc):  # operational: stop the run instead of scoring 0 on every trial
                rec.finish("out_of_credits", error=repr(exc)[:500])
                raise OutOfCredits(repr(exc)[:300]) from exc
            continue
        choice = resp.choices[0]
        parsed = choice.message.parsed
        rec.add_call(model, step, resp.usage, choice.finish_reason,
                     error=None if parsed else "unparsed", elapsed_ms=int((time.time() - started) * 1000))
        if parsed:
            return parsed
    return None


def run_agent(model: str, harness_url: str, task_text: str, rec: TrialRecorder, hint: str = "",
              verbose: bool = True, effort: str | None = None) -> None:
    client = OpenAI(timeout=REQUEST_TIMEOUT_S)
    vm = EcomRuntimeClientSync(harness_url)
    prompt = system_prompt(hint)
    rec.event("system_prompt", content=prompt)
    log = [{"role": "system", "content": prompt}]

    for cmd in [Req_Tree(level=2, tool="tree", root="/"), Req_Read(path="/AGENTS.MD", tool="read"),
                Req_Exec(path="/bin/date", tool="exec"), Req_Exec(path="/bin/id", tool="exec")]:
        try:
            out = format_result(cmd, dispatch(vm, cmd))
        except ConnectError as exc:
            out = str(exc.message)
        rec.event("bootstrap", call=cmd, output=out)
        if verbose:
            print(f"{term.GREEN}AUTO{term.CLR}: {out}")
        log.append({"role": "user", "content": out})
    log.append({"role": "user", "content": task_text})

    for i in range(MAX_STEPS):
        step = f"step_{i + 1}"
        rec.stats["steps"] += 1
        job = _next_step(client, model, log, rec, i + 1)
        if job is None:
            return rec.finish("parse_failure")
        fn = job.function
        if verbose:
            print(f"Next {step}... {job.plan_remaining_steps_brief[0]}\n  {fn}")
        log.append({"role": "assistant", "content": job.plan_remaining_steps_brief[0], "tool_calls": [{
            "type": "function", "id": step,
            "function": {"name": fn.__class__.__name__, "arguments": fn.model_dump_json()}}]})
        error = None
        try:
            txt = format_result(fn, dispatch(vm, fn))
        except ConnectError as exc:
            txt = error = f"{exc.code}: {exc.message}"
            rec.stats["tool_errors"] += 1
        rec.event("step", n=i + 1, state=job.current_state, plan=job.plan_remaining_steps_brief, call=fn,
                  output=txt, error=error)
        if verbose:
            print(f"{term.RED if error else term.GREEN}{'ERR' if error else 'OUT'}{term.CLR}: {txt}")

        if isinstance(fn, ReportTaskCompletion):
            rec.stats["outcome"] = fn.outcome
            if error:
                return rec.finish("answer_failed", answer=fn, error=error)
            rec.stats["answered"] = True
            if verbose:
                print(f"{term.GREEN if fn.outcome == 'OUTCOME_OK' else term.YELLOW}{fn.outcome}{term.CLR}: "
                      f"{fn.message}\n  refs: {fn.grounding_refs}")
            return rec.finish("answered", answer=fn)
        log.append({"role": "tool", "content": txt, "tool_call_id": step})
    rec.finish("step_limit")
