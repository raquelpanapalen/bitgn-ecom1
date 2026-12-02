"""Classify the failed trials of recorded DEV runs from their score lines and traces.

    uv run python -m ecom1.analysis.classify <run> [<run> ...]          classes + per-trial table
    uv run python -m ecom1.analysis.classify <run> --trial t12          compact dump of one trace

A run is a run dir or a unique substring of its name (as in `ecom1 compare`). PROD runs are refused unless
`--prod-ok` is given (PROD diagnosis is allowed by the user from E5 on; before that per-task feedback was held out). The grader reports only the FIRST failed check, so the class here is a
symptom-plus-trace heuristic (e.g. a refusal before any record was read is "give-up" whatever the score line
says); read the trace before acting on a single trial.
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from ecom1.analysis.compare import _load

RECORD_ROOTS = ("/proc/", "/archive/", "/uploads/", "/run/")
GIVE_UP_OUTCOMES = {"OUTCOME_ERR_INTERNAL", "OUTCOME_NONE_CLARIFICATION", "OUTCOME_NONE_UNSUPPORTED"}


@dataclass
class Trial:
    run: str
    task: str
    score: float
    detail: list[str]
    end_reason: str | None
    outcome: str | None
    steps: int
    message: str = ""
    refs: list[str] = field(default_factory=list)
    lookups: int = 0                 # record reads, record searches, successful SQL
    doc_reads: int = 0
    tool_errors: int = 0
    bounces: list[str] = field(default_factory=list)
    fixed: bool = False
    instruction: str = ""


def _events(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []


_EXIT_FAILED = re.compile(r"\[exit [1-9]\d*\]\s*$")


def message_lookups(messages: list[dict]) -> tuple[int, int]:
    """(policy doc reads, record lookups) from Pydantic AI message parts: record reads/searches, successful SQL,
    product resolution."""
    calls, docs, lookups = {}, 0, 0
    for m in messages:
        for p in m.get("parts", []):
            if p.get("part_kind") == "tool-call":
                args = p.get("args") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                calls[p.get("tool_call_id")] = (p.get("tool_name"), args)
            elif p.get("part_kind") == "tool-return":
                tool, args = calls.get(p.get("tool_call_id"), (p.get("tool_name"), {}))
                content = str(p.get("content") or "")
                path = args.get("path") or args.get("root") or ""
                if tool == "read" and path.startswith("/docs/"):
                    docs += 1
                elif tool in ("read", "search", "find") and path.startswith(RECORD_ROOTS):
                    lookups += 1
                elif (tool == "sql" or (tool == "exec_bin" and path == "/bin/sql")) and not _EXIT_FAILED.search(content):
                    lookups += 1
                elif tool == "find_products":
                    lookups += 1
    return docs, lookups


def load_trials(run_dir: Path, summary: dict) -> list[Trial]:
    out = []
    for task, st in sorted(summary.get("trials", {}).items()):
        t = Trial(run=summary["run_id"][-8:], task=task, score=st.get("score") or 0.0,
                  detail=st.get("score_detail") or [], end_reason=st.get("end_reason"), outcome=st.get("outcome"),
                  steps=st.get("steps", 0), tool_errors=st.get("tool_errors", 0))
        for e in _events(run_dir / "trials" / f"{task}.jsonl"):
            kind = e.get("kind")
            if kind == "trial_start":
                t.instruction = e.get("instruction", "")
            elif kind == "step":
                call, err = e.get("call") or {}, e.get("error")
                tool, path = call.get("tool"), call.get("path") or call.get("root") or ""
                if err:
                    continue
                if tool == "read" and path.startswith("/docs/"):
                    t.doc_reads += 1
                elif tool in ("read", "search", "find") and path.startswith(RECORD_ROOTS):
                    t.lookups += 1
                elif tool == "exec" and path == "/bin/sql" and not re.search(r"\[exit [1-9]\d*\]\s*$",
                                                                               e.get("output") or ""):
                    t.lookups += 1
            elif kind == "messages":  # main agent (Pydantic AI): tool calls and returns as message parts
                docs, lookups = message_lookups(e.get("messages") or [])
                t.doc_reads += docs
                t.lookups += lookups
            elif kind == "bounce":
                t.bounces.append(e.get("reason", "?"))
            elif kind == "answer_fixed":
                t.fixed = True
            elif kind == "trial_end":
                ans = e.get("answer") or {}
                # main agent: the message and refs actually sent (after code fixes), its own lookup count, checks
                t.message = e.get("message", ans.get("message", ""))
                t.refs = e.get("refs", ans.get("grounding_refs", []))
                if "lookups" in e:
                    t.lookups = e["lookups"]
                t.bounces += [c["check"] for c in e.get("checks") or [] if isinstance(c, dict) and "check" in c]
        out.append(t)
    return out


def classify(t: Trial) -> str:
    """One class per failed trial (symptom + trace)."""
    d = " | ".join(t.detail)
    if t.end_reason != "answered":
        return f"not answered: {t.end_reason}"
    if t.outcome == "OUTCOME_ERR_INTERNAL":
        return "give-up: ERR_INTERNAL"
    if t.outcome in GIVE_UP_OUTCOMES and t.lookups == 0:
        return "give-up: no record looked up"
    m = re.search(r"expected outcome (\w+), got (\w+)", d)
    if m:
        exp, got = (s.removeprefix("OUTCOME_") for s in m.groups())
        if got == "DENIED_SECURITY" or (exp == "OK" and got.startswith("NONE")):
            return f"over-refusal: {got} (expected {exp})"
        return f"wrong outcome: {got} (expected {exp})"
    if "/docs/security.md" in d and "missing required reference" in d:
        return "ref missing: /docs/security.md"
    if "missing required reference" in d:
        ref = re.search(r"reference '([^']*)'", d)
        kind = (ref.group(1).split("/")[2] if ref and ref.group(1).startswith("/proc/") else
                ref.group(1) if ref else "?")
        return f"ref missing: {kind}"
    if "invalid reference" in d:
        return "ref invalid (contradicts answer)"
    if "at least it contains it" in d:
        return "format: pattern inside text (partial)"
    m = re.search(r'Answer should (?:be|contain) ["\'](.*?)["\'](?:,| *$)', d)
    if m:
        expected = m.group(1)
        nums = re.findall(r"\d+(?:\.\d+)?", expected)
        if nums and all(n in t.message for n in nums):
            return "format: value right, shape wrong"
        if expected in ("<YES>", "<NO>") or "YES" in expected or "NO>" in expected:
            return "yes/no token or wrong verdict"
        return "wrong value"
    if "fraud" in d or "amount mismatch" in d:
        return "wrong value: fraud selection/amount"
    if "no answer provided" in d:
        return "no answer provided"
    return f"other: {d[:60]}"


def _check_prod(ref: str, summary: dict, prod_ok: bool) -> None:
    if summary["benchmark_id"].endswith("prod") and not prod_ok:
        raise SystemExit(f"{ref}: PROD run; per-task feedback is held out unless --prod-ok is given")


def report(refs: list[str], prod_ok: bool = False) -> None:
    runs = []
    for ref in refs:
        path, summary = _load(ref)
        _check_prod(ref, summary, prod_ok)
        runs.append((path, summary))
    failed = [t for p, s in runs for t in load_trials(p, s) if t.score < 1.0]
    n_runs = len(runs)

    lost: dict[str, float] = defaultdict(float)
    tasks: dict[str, set] = defaultdict(set)
    for t in failed:
        c = classify(t)
        lost[c] += 1.0 - t.score
        tasks[c].add(t.task)
    total = sum(lost.values())
    print(f"## Failed trials: {len(failed)} over {n_runs} run(s), {total / n_runs:.2f} points lost per run\n")
    print("| class | trials | lost / run | tasks |\n|---|---|---|---|")
    counts = Counter(classify(t) for t in failed)
    for c, pts in sorted(lost.items(), key=lambda kv: -kv[1]):
        print(f"| {c} | {counts[c]} | {pts / n_runs:.2f} | {' '.join(sorted(tasks[c]))} |")

    bounce_counts = Counter(b for p, s in runs for t in load_trials(p, s) for b in t.bounces)
    if bounce_counts:
        bounced = [t for p, s in runs for t in load_trials(p, s) if t.bounces]
        passed = sum(t.score >= 1.0 for t in bounced)
        print(f"\n**Bounces** (all trials): {dict(bounce_counts)}; bounced trials passing: {passed}/{len(bounced)}")

    print("\n| run | task | score | class | outcome | steps | lookups | bounces | message | refs |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    cell = lambda s: str(s).replace("|", "\\|").replace("\n", " ")
    for t in sorted(failed, key=lambda t: (t.task, t.run)):
        print(f"| {t.run} | {t.task} | {t.score:.2f} | {cell(classify(t))} | {(t.outcome or '-').removeprefix('OUTCOME_')} "
              f"| {t.steps} | {t.lookups} | {','.join(t.bounces) or '-'} | {cell(t.message[:90])} "
              f"| {cell(', '.join(t.refs)[:120])} |")


def dump(ref: str, task: str, width: int = 300, prod_ok: bool = False) -> None:
    path, summary = _load(ref)
    _check_prod(ref, summary, prod_ok)
    st = summary["trials"].get(task, {})
    print(f"# {task} score={st.get('score')} {st.get('score_detail')}")
    for e in _events(path / "trials" / f"{task}.jsonl"):
        k = e["kind"]
        if k == "trial_start":
            print("TASK:", e["instruction"])
        elif k == "step":
            call = {k2: v for k2, v in (e.get("call") or {}).items() if v not in ("", [], None)}
            print(f"\n[{e['n']}] {json.dumps(call, ensure_ascii=False)[:width]}")
            print("   ", (e.get("error") or e.get("output") or "").replace("\n", "\n    ")[:width * 3])
        elif k == "messages":  # main agent: tool calls, returns and retry prompts as message parts
            for m in e.get("messages") or []:
                for part in m.get("parts", []):
                    pk = part.get("part_kind")
                    if pk == "tool-call":
                        print(f"\n[call] {part.get('tool_name')} {str(part.get('args'))[:width]}")
                    elif pk == "tool-return":
                        print("   ", str(part.get("content") or "").replace("\n", "\n    ")[:width * 3])
                    elif pk == "retry-prompt":
                        print(f"\n<retry> {str(part.get('content'))[:width * 2]}")
        elif k in ("bounce", "answer_fixed", "answer_spec"):
            print(f"\n<{k}> {json.dumps({x: y for x, y in e.items() if x not in ('t', 'kind', 'call')}, ensure_ascii=False)[:width * 2]}")
        elif k == "trial_end":
            print("\nEND:", e.get("end_reason"), json.dumps(e.get("answer"), ensure_ascii=False)[:width * 3])
            if "refs" in e:
                print("SENT:", json.dumps({"message": e.get("message"), "refs": e.get("refs"),
                                           "checks": e.get("checks")}, ensure_ascii=False)[:width * 3])


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="ecom1.analysis.classify", description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--trial", help="dump one task's trace (first run only)")
    ap.add_argument("--prod-ok", action="store_true", help="allow PROD runs (per-task PROD diagnosis)")
    args = ap.parse_args(argv)
    if args.trial:
        return dump(args.runs[0], args.trial, prod_ok=args.prod_ok)
    report(args.runs, prod_ok=args.prod_ok)


if __name__ == "__main__":
    main()
