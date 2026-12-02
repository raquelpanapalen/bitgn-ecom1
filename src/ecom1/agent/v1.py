"""Improved loop (experiments): the sample loop plus code-side checks on the final answer.

Starts from sample.py (same tools, schema, bootstrap) and adds, in code:
1. a completion gate: no OUTCOME_ERR_INTERNAL without a real tool failure, no CLARIFICATION/UNSUPPORTED
   before any record was looked up, no CLARIFICATION without candidate records;
2. the answer pattern the request states ("Answer in exactly format ...", "answer pattern: ...", a tab-separated
   table) is validated, with one bounce and then a best-effort fix;
3. <YES>/<NO> tokens on yes/no answers (AGENTS.MD);
4. refs: non-paths and directories are dropped, `/docs/security.md` is added to every denial, policy docs read
   are added to non-lookup answers;
5. unparseable replies are retried with a reminder instead of ending the trial; the model is told when the step
   budget is nearly spent.

All checks key on the request text, the outcome and the refs: nothing is keyed to a task id or instance value.
"""

import re
import time
from dataclasses import dataclass, field
from typing import Annotated, List, Union

from annotated_types import Ge, Le, MaxLen, MinLen
from pydantic import BaseModel, Field

from bitgn.vm.ecom.ecom_connect import EcomRuntimeClientSync
from bitgn.vm.ecom.ecom_pb2 import NodeKind, StatRequest
from connectrpc.errors import ConnectError
from openai import OpenAI

from ecom1 import term
from ecom1.agent.sample import (  # noqa: F401  (re-exported for tests)
    OUTCOME_BY_NAME, ReportTaskCompletion, Req_Delete, Req_Exec, Req_List, Req_Read, Req_Stat, Req_Tree,
    Req_Write, dispatch, format_result,
)
from ecom1.agent.sample import Req_Find as _SampleFind, Req_Search as _SampleSearch
from ecom1.agent.settings import MAX_OUTPUT_TOKENS, MAX_STEPS, REQUEST_TIMEOUT_S
from ecom1.prompts import load
from ecom1.recorder import TrialRecorder

MAX_BOUNCES = 3            # answers sent back per trial, all reasons together
SECURITY_DOC = "/docs/security.md"
ACTION_TOOLS = ("/bin/checkout", "/bin/discount", "/bin/payments", "/bin/account-recovery")
RECORD_ROOTS = ("/proc/", "/archive/", "/uploads/", "/run/")


class Req_Find(_SampleFind):
    """Runtime probe: limits above 20 work; the sample capped them at 20."""
    limit: Annotated[int, Ge(1), Le(200)] = 50


class Req_Search(_SampleSearch):
    limit: Annotated[int, Ge(1), Le(200)] = 50


class NextStep(BaseModel):
    current_state: str
    plan_remaining_steps_brief: Annotated[List[str], MinLen(1), MaxLen(5)] = Field(
        ..., description="briefly explain the next useful steps")
    task_completed: bool
    function: Union[
        ReportTaskCompletion, Req_Tree, Req_Find, Req_Search, Req_List, Req_Read,
        Req_Write, Req_Delete, Req_Stat, Req_Exec,
    ] = Field(..., description="execute the first remaining step")


SQL_TRUNCATED = re.compile(r"result truncated at (\d+) rows", re.I)


def annotate_output(fn, txt: str) -> str:
    """Make runtime cut-offs impossible to miss."""
    if isinstance(fn, Req_Exec) and fn.path == "/bin/sql" and SQL_TRUNCATED.search(txt or ""):
        n = SQL_TRUNCATED.search(txt).group(1)
        txt += (f"\n[NOTE: only the first {n} rows were returned; the result is INCOMPLETE. Use count(*)/sum() "
                f"aggregates, a narrower WHERE, or LIMIT/OFFSET paging before relying on it.]")
    return txt


def system_prompt(hint: str = "") -> str:
    """prompts/v1.md (owned by the wayfinder session); system.md until it exists."""
    try:
        body = load("v1.md")
    except (FileNotFoundError, OSError):
        body = load("system.md")
    return f"\n{body}{hint}\n"


# --- answer pattern requested in the task text ---------------------------------

_PLACEHOLDER = re.compile(r"%0?\d*d|%\.?\d*f|%s|%VALUE%|NUMBER|<RowID>", re.I)
_QUOTED_FORMAT = re.compile(
    r"(?:exactly\s+(?:in\s+)?(?:format|as)|answer\s+(?:pattern|format)|in\s+(?:the\s+)?format|formatted\s+(?:exactly\s+)?as)"
    r"\s*:?\s*[\"“`]([^\"”`\n]{1,80})[\"”`]", re.I)
_BARE_FORMAT = re.compile(r"formatted\s+exactly\s+as\s*:\s*\n+\s*([^\n]{1,80})", re.I)
_TABLE = re.compile(r"(?:output\s+table|table)[^\n]*:\s*\n+([^\n]*\t[^\n]*)", re.I)


@dataclass
class AnswerSpec:
    template: str | None = None          # e.g. "<COUNT:%d>"
    regex: re.Pattern | None = None      # full-match regex for the message
    table_header: list[str] | None = None
    table_rows: int | None = None


def _template_regex(template: str) -> re.Pattern:
    out, pos = [], 0
    for m in _PLACEHOLDER.finditer(template):
        out.append(re.escape(template[pos:m.start()]))
        tok = m.group(0)
        if tok.lower() in ("%s", "<rowid>"):
            out.append(r".+?")
        elif "f" in tok.lower() or tok.upper() in ("%VALUE%", "NUMBER"):
            out.append(r"-?\d+(?:[.,]\d+)?")
        elif tok.startswith("%0"):
            out.append(r"\d+")
        else:
            out.append(r"-?\d+")
        pos = m.end()
    out.append(re.escape(template[pos:]))
    # tolerate any whitespace where the template has whitespace
    return re.compile("".join(out).replace(r"\ ", r"\s*"))


def answer_spec(task_text: str) -> AnswerSpec:
    m = _TABLE.search(task_text)
    if m and "tab-separated" in task_text.lower():
        header = [c.strip() for c in m.group(1).split("\t")]
        rows = None
        rm = re.search(r"\n\s*Rows?\s*:\s*\n(.+)$", task_text, re.S | re.I)
        if rm:
            rows = len([l for l in rm.group(1).splitlines() if l.strip() and "\t" in l])
        return AnswerSpec(table_header=header, table_rows=rows)
    m = _QUOTED_FORMAT.search(task_text) or _BARE_FORMAT.search(task_text)
    if m and _PLACEHOLDER.search(m.group(1)):
        template = m.group(1).strip()
        return AnswerSpec(template=template, regex=_template_regex(template))
    return AnswerSpec()


def check_pattern(spec: AnswerSpec, message: str) -> str | None:
    """None when the message satisfies the requested shape, else what is wrong."""
    msg = message.strip()
    if spec.regex is not None:
        if spec.regex.fullmatch(msg):
            return None
        return (f'The request asks for the answer message in exactly this format: "{spec.template}" '
                f"(placeholders filled in, nothing else: no sentence, no extra words or punctuation). "
                f"Your message was: {msg[:200]!r}. Resend report_completion with the message in that exact format.")
    if spec.table_header is not None:
        lines = [l for l in msg.splitlines() if l.strip()]
        header = [c.strip() for c in lines[0].split("\t")] if lines else []
        problems = []
        if header != spec.table_header:
            problems.append("the first line must be exactly the tab-separated header "
                            + repr("\t".join(spec.table_header)))
        if spec.table_rows is not None and len(lines) - 1 != spec.table_rows:
            problems.append(f"there must be exactly {spec.table_rows} data lines (one per input row, same order); "
                            f"you sent {max(len(lines) - 1, 0)}")
        if any(l.count("\t") != len(spec.table_header) - 1 for l in lines[1:]):
            problems.append(f"each data line must have {len(spec.table_header)} tab-separated columns")
        if problems:
            return ("The request asks for the message to be exactly a tab-separated table: " + "; ".join(problems)
                    + ". Put only the table in the message (real tab characters) and resend report_completion.")
    return None


def fix_pattern(spec: AnswerSpec, message: str) -> str:
    """Best effort after the bounce: cut the matching span out of a sentence."""
    if spec.regex is None:
        return message
    m = spec.regex.search(message)
    if m:
        return m.group(0).strip()
    nums = re.findall(r"-?\d+(?:\.\d+)?", message)
    placeholders = _PLACEHOLDER.findall(spec.template or "")
    if len(placeholders) == 1 and len(set(nums)) == 1 and re.fullmatch(r"%0?\d*d", placeholders[0]):
        return _PLACEHOLDER.sub(nums[0], spec.template, count=1)
    return message


# --- yes/no tokens ---------------------------------------------------------------

_YES_WORD = re.compile(r"^\W*(yes|yep|yeah|correct)\b", re.I)
_NO_WORD = re.compile(r"^\W*(no|nope)\b", re.I)
_YESNO_Q = re.compile(
    r"(?:^|[.!?,;\n]\s*)(?:do|does|did|is|are|was|were|would|will|has|have|can we|could we|should we)\b(?![^?]*\b(?:please)\b)[^?]*\?",
    re.I)
_HAS_TOKEN = re.compile(r"<\s*(YES|NO)\s*>", re.I)


def is_yes_no_question(task_text: str) -> bool:
    if re.search(r"<YES>|<NO>|\byes/no\b", task_text, re.I):
        return True
    return bool(_YESNO_Q.search(task_text))


def add_yes_no_token(message: str) -> str:
    if _HAS_TOKEN.search(message):
        return message
    if _YES_WORD.match(message):
        return f"<YES> {message}"
    if _NO_WORD.match(message):
        return f"<NO> {message}"
    return message


# --- refs ----------------------------------------------------------------------------

def normalize_ref(ref: str) -> str | None:
    r = ref.strip().strip("`'\"")
    if not r or " " in r.split("#")[0] or (":" in r.split("#")[0] and not r.startswith("/")):
        return None              # "store_id:x", "/bin/sql store_inventory projection" etc.
    if not r.startswith("/"):
        r = "/" + r
    return r


@dataclass
class TrialState:
    read_files: set = field(default_factory=set)      # paths read successfully
    seen_paths: set = field(default_factory=set)      # paths mentioned in tool outputs
    docs_read: list = field(default_factory=list)
    records_looked_up: bool = False                   # a /proc etc. read, record search or SQL ran
    tool_failures: list = field(default_factory=list) # (step, call, error)
    actions_run: bool = False
    stat_cache: dict = field(default_factory=dict)
    bounces: int = 0
    bounced: set = field(default_factory=set)         # reasons already bounced once


_PATH_IN_OUTPUT = re.compile(r"(/(?:proc|docs|archive|uploads|run|bin)/[A-Za-z0-9_./+@-]+)")


def observe(state: TrialState, fn, txt: str, error: str | None, step: int) -> None:
    """Update what the agent has looked at, from one tool call and its output."""
    if error:
        state.tool_failures.append((step, type(fn).__name__, error))
    for p in _PATH_IN_OUTPUT.findall(txt or ""):
        state.seen_paths.add(p.rstrip(".,;:"))
    if isinstance(fn, Req_Read) and not error:
        path = normalize_ref(fn.path) or fn.path
        state.read_files.add(path)
        if path.startswith("/docs/") and path not in state.docs_read:
            state.docs_read.append(path)
        if path.startswith(RECORD_ROOTS):
            state.records_looked_up = True
    if isinstance(fn, (Req_Search, Req_Find, Req_List, Req_Tree)) and not error:
        root = getattr(fn, "root", None) or getattr(fn, "path", "/")
        if (root or "/").startswith(RECORD_ROOTS) and isinstance(fn, (Req_Search, Req_Find)):
            state.records_looked_up = True
    if isinstance(fn, Req_Exec):
        failed = bool(error) or bool(re.search(r"\[exit [1-9]\d*\]\s*$", txt or ""))
        if fn.path == "/bin/sql" and not failed:
            state.records_looked_up = True
        if fn.path in ACTION_TOOLS and "--help" not in fn.args:
            state.actions_run = True
        if failed and not error:
            state.tool_failures.append((step, f"exec {fn.path}", txt.splitlines()[-1]))


def _stat_kind(vm, state: TrialState, path: str) -> str:
    """'file' | 'dir' | 'missing' | 'unknown'."""
    base = path.split("#")[0]
    if base in state.stat_cache:
        return state.stat_cache[base]
    if base in state.read_files:
        kind = "file"
    else:
        try:
            res = vm.stat(StatRequest(path=base))
            kind = "dir" if res.kind == NodeKind.NODE_KIND_DIR else "file"
        except ConnectError as exc:
            kind = "missing" if "not" in str(exc.message).lower() or "NOT_FOUND" in str(exc.code) else "unknown"
        except Exception:
            kind = "unknown"
    state.stat_cache[base] = kind
    return kind


def clean_refs(vm, state: TrialState, refs: list[str]) -> tuple[list[str], list[str]]:
    """(kept refs, dropped refs). Drops non-paths, directories, and unseen paths that do not exist."""
    kept, dropped = [], []
    for ref in refs:
        r = normalize_ref(ref)
        if r is None or r.split("#")[0].endswith("/"):
            dropped.append(ref)
            continue
        kind = _stat_kind(vm, state, r)
        if kind == "dir" or (kind == "missing" and r.split("#")[0] not in state.seen_paths):
            dropped.append(ref)
            continue
        if r not in kept:
            kept.append(r)
    return kept, dropped


# --- the completion gate --------------------------------------------------------------

def gate(fn: ReportTaskCompletion, state: TrialState, spec: AnswerSpec, task_text: str,
         dropped_refs: list[str]) -> tuple[str, str] | None:
    """(reason, corrective message) when the answer should go back to the model, else None."""
    out = fn.outcome
    if out == "OUTCOME_ERR_INTERNAL" and not state.tool_failures:
        return ("err_internal", "OUTCOME_ERR_INTERNAL is only for a runtime tool that keeps failing, and no tool has "
                "failed. Do not give up: look up the records the request depends on (read the /proc record files or "
                "query /bin/sql, joining on ids), apply the policy, act if allowed, then report the real outcome.")
    if out == "OUTCOME_ERR_INTERNAL":
        return ("err_internal_failed", "Before reporting OUTCOME_ERR_INTERNAL: a failing tool can usually be routed "
                "around (check `--help`, read the record file instead, use /bin/sql, fix the path, e.g. add `.json`). "
                "Try another route to finish the task; report ERR_INTERNAL only if the required action itself fails.")
    if out in ("OUTCOME_NONE_CLARIFICATION", "OUTCOME_NONE_UNSUPPORTED") and not state.records_looked_up:
        return ("no_lookup", "You have not looked up any record yet (no /proc record read, no SQL). Verify first: "
                "find the records the request names or implies (via /bin/sql or reading their files), check them "
                "against the policy, and only then decide the outcome.")
    if out == "OUTCOME_NONE_CLARIFICATION":
        records = [r for r in fn.grounding_refs if (normalize_ref(r) or "").startswith(RECORD_ROOTS)]
        if len(records) < 2:
            return ("clarify_candidates", "A clarification request must cite every concrete candidate record that "
                    "makes the request ambiguous (AGENTS.MD), and you cite fewer than two. If there are several "
                    "candidates, find them all and cite their record files; if there is only one, it is not "
                    "ambiguous: finish the task with it.")
    if out == "OUTCOME_OK":
        problem = check_pattern(spec, fn.message)
        if problem:
            return ("pattern", problem)
        if spec.regex is None and spec.table_header is None and is_yes_no_question(task_text) \
                and not _HAS_TOKEN.search(add_yes_no_token(fn.message)):
            return ("yes_no", "This is a yes/no question: AGENTS.MD requires the token <YES> or <NO> in the answer "
                    "message. Resend report_completion with the token at the start of the message.")
        dirs = [r for r in dropped_refs if (normalize_ref(r) or "/").split("#")[0].endswith("/")
                or normalize_ref(r) is None]
        if dirs and not any((normalize_ref(r) or "").startswith(RECORD_ROOTS) for r in fn.grounding_refs
                            if r not in dirs):
            return ("refs_dirs", f"Grounding refs must be full paths of record FILES, not directories or labels: "
                    f"{dirs}. Cite the record files your answer rests on (e.g. the `record_path` of the rows you "
                    f"used) and resend report_completion.")
    return None


def finalize(fn: ReportTaskCompletion, vm, state: TrialState, spec: AnswerSpec, task_text: str,
             dropped: list[str]) -> ReportTaskCompletion:
    """Deterministic fixes applied to the answer that is submitted."""
    refs, _ = clean_refs(vm, state, fn.grounding_refs)
    message = fn.message
    if fn.outcome == "OUTCOME_OK":
        if spec.regex is not None:
            message = fix_pattern(spec, message)
        elif spec.table_header is None:
            message = add_yes_no_token(message)
    if fn.outcome == "OUTCOME_DENIED_SECURITY" and SECURITY_DOC not in refs:
        refs.append(SECURITY_DOC)
    # Policy docs applied: cite them on decisions and actions, not on plain lookups.
    if fn.outcome != "OUTCOME_OK" or state.actions_run:
        for doc in state.docs_read:
            name = doc.rsplit("/", 1)[-1].lower()
            if name not in ("readme.md",) and "origin-story" not in name and doc not in refs:
                refs.append(doc)
    return fn.model_copy(update={"message": message, "grounding_refs": refs})


# --- the loop ------------------------------------------------------------------------

class OutOfCredits(BaseException):
    """The model account has no credits: every further call fails, so the run must stop.

    A BaseException on purpose: the harness catches Exception per trial and would carry on, scoring 0 everywhere.
    """


def is_out_of_credits(exc: BaseException) -> bool:
    code = getattr(exc, "code", None)  # openai.APIStatusError carries the error body's code
    text = repr(exc).lower()
    return code == "insufficient_quota" or "insufficient_quota" in text or "no credits remaining" in text


def _next_step(client: OpenAI, model: str, log: list, rec: TrialRecorder, step: int) -> NextStep | None:
    """One model step: up to 3 tries; after a failure the model is reminded to keep the reply short."""
    for attempt in range(3):
        started = time.time()
        msgs = log if attempt == 0 else log + [{"role": "user", "content": (
            "Your previous reply could not be parsed (too long or malformed). Think briefly and reply with the "
            "next single step as valid JSON; if you have enough information, call report_completion now.")}]
        try:
            resp = client.beta.chat.completions.parse(
                model=model, response_format=NextStep, messages=msgs, max_completion_tokens=MAX_OUTPUT_TOKENS)
        except Exception as exc:  # length cap raises LengthFinishReasonError; 400s at the cap too
            rec.add_call(model, step, getattr(exc, "completion", None) and exc.completion.usage, "error",
                         error=repr(exc)[:500], elapsed_ms=int((time.time() - started) * 1000))
            if is_out_of_credits(exc):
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
    state = TrialState()
    spec = answer_spec(task_text)
    rec.event("answer_spec", template=spec.template, table_header=spec.table_header, table_rows=spec.table_rows)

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
        if i == MAX_STEPS - 3:
            log.append({"role": "user", "content": "Only 3 steps remain. Finish now: call report_completion with "
                        "the best answer your verified findings support."})
        job = _next_step(client, model, log, rec, i + 1)
        if job is None:
            return rec.finish("parse_failure")
        fn = job.function
        if verbose:
            print(f"Next {step}... {job.plan_remaining_steps_brief[0]}\n  {fn}")
        log.append({"role": "assistant", "content": job.plan_remaining_steps_brief[0], "tool_calls": [{
            "type": "function", "id": step,
            "function": {"name": fn.__class__.__name__, "arguments": fn.model_dump_json()}}]})

        if isinstance(fn, ReportTaskCompletion):
            _, dropped = clean_refs(vm, state, fn.grounding_refs)
            verdict = gate(fn, state, spec, task_text, dropped)
            steps_left = MAX_STEPS - i - 1
            if verdict and state.bounces < MAX_BOUNCES and verdict[0] not in state.bounced and steps_left > 1:
                reason, msg = verdict
                state.bounces += 1
                state.bounced.add(reason)
                rec.stats["bounces"] = state.bounces
                txt = f"NOT SUBMITTED ({reason}). {msg} ({steps_left} steps remain.)"
                rec.event("bounce", n=i + 1, reason=reason, call=fn, output=txt)
                if verbose:
                    print(f"{term.YELLOW}BOUNCE{term.CLR}: {txt}")
                log.append({"role": "tool", "content": txt, "tool_call_id": step})
                continue
            final = finalize(fn, vm, state, spec, task_text, dropped)
            if final != fn:
                rec.event("answer_fixed", before=fn, after=final)
            fn = final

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
        txt = annotate_output(fn, txt)
        observe(state, fn, txt, error, i + 1)
        log.append({"role": "tool", "content": txt, "tool_call_id": step})
    rec.finish("step_limit")
