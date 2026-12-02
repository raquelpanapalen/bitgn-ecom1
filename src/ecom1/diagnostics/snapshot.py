"""Model-free workspace snapshot: one full run, every trial dumped to disk, nothing changed.

Each trial walks the workspace (listing every directory, reading every file except
in very large directories, where it samples), runs `--help` on every `/bin` tool, dumps
the SQL schema and row counts, then answers OUTCOME_NONE_CLARIFICATION. The run's
score is meaningless; the point is the files under runs/<run>/snapshots/<task>/.
"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from bitgn.harness_connect import HarnessServiceClientSync
from bitgn.harness_pb2 import EndTrialRequest, StartRunRequest, StartTrialRequest, SubmitRunRequest
from bitgn.vm.ecom.ecom_connect import EcomRuntimeClientSync
from bitgn.vm.ecom.ecom_pb2 import (
    AnswerRequest, ExecRequest, ListRequest, NodeKind, Outcome, ReadRequest,
)
from connectrpc.errors import ConnectError

from ecom1.config import Settings
from ecom1.runner.recorder import RUNS_DIR

RUN_NAME = "@raquelpanapalen workspace-snapshot (no model, not a score)"
FULL_DIR_LIMIT = 200   # directories with more entries are sampled, not read in full
SAMPLES = 5            # files read from a sampled directory
SUBTREE_BUDGET = 60    # files read per /proc/<folder> subtree (the catalogue nests ~900 small dirs)


def _err(exc: ConnectError) -> str:
    return f"ERROR {exc.code}: {exc.message}"


def _exec(vm, path: str, args: list[str] | None = None, stdin: str = "") -> dict:
    try:
        r = vm.exec(ExecRequest(path=path, args=args or [], stdin=stdin))
        return {"exit_code": r.exit_code, "stdout": r.stdout, "stderr": r.stderr}
    except ConnectError as exc:
        return {"error": _err(exc)}


def _sql(vm, query: str) -> dict:
    return _exec(vm, "/bin/sql", stdin=query)


def snapshot_workspace(vm, out: Path) -> dict:
    """Walk and dump one workspace. Returns the manifest (also written to manifest.json)."""
    files_dir = out / "files"
    manifest: dict = {"dirs": {}, "sampled_dirs": {}, "files": {}, "errors": []}
    budget: dict[str, int] = {}

    def subtree(path: str) -> str | None:
        parts = path.strip("/").split("/")
        return "/" + "/".join(parts[:2]) if parts[0] == "proc" and len(parts) > 2 else None

    def walk(path: str) -> None:
        try:
            entries = list(vm.list(ListRequest(path=path)).entries)
        except ConnectError as exc:
            manifest["errors"].append(f"list {path}: {_err(exc)}")
            return
        names = [e.name + ("/" if e.kind == NodeKind.NODE_KIND_DIR else "") for e in entries]
        manifest["dirs"][path] = len(entries)
        sampled = len(entries) > FULL_DIR_LIMIT
        if sampled:
            manifest["sampled_dirs"][path] = {"count": len(entries), "first": names[:20]}
        files_read = 0
        for e in entries:
            child = f"{path.rstrip('/')}/{e.name}"
            if e.kind == NodeKind.NODE_KIND_DIR:
                walk(child)
            elif e.name.lower() == "readme.md":
                read(child)
            elif (not sampled or files_read < SAMPLES) and budget.get(subtree(child), 0) < SUBTREE_BUDGET:
                files_read += 1
                if (key := subtree(child)) is not None:
                    budget[key] = budget.get(key, 0) + 1
                read(child)
            else:
                manifest["files"].setdefault(child, {"read": False})

    def read(path: str) -> None:
        try:
            r = vm.read(ReadRequest(path=path))
        except ConnectError as exc:
            manifest["files"][path] = {"read": False, "error": _err(exc)}
            return
        dest = files_dir / path.lstrip("/")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(r.content)
        manifest["files"][path] = {"read": True, "bytes": len(r.content), "content_type": r.content_type,
                                   "truncated": r.truncated}

    walk("/")
    write = lambda: (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    write()
    tools = sorted(p for p in manifest["files"] if p.startswith("/bin/") and not p.endswith(".md"))
    tools += sorted(p.rstrip("/") for p in manifest["dirs"] if p.startswith("/bin/"))
    manifest["tools"] = {}
    for tool in ["/bin/date", "/bin/id"]:
        manifest["tools"][tool] = {"run": _exec(vm, tool)}
    for tool in sorted(set(tools) | {"/bin/sql"}):
        manifest["tools"].setdefault(tool, {})["help"] = _exec(vm, tool, ["--help"])
        write()  # a tool that hangs or fails still leaves everything before it on disk

    schema = _sql(vm, "select type, name, sql from sqlite_schema where sql is not null order by type, name;")
    manifest["sql_schema"] = schema
    tables = _sql(vm, "select name from sqlite_schema where type in ('table','view') order by name;")
    counts = {}
    for name in (tables.get("stdout") or "").splitlines()[1:]:
        name = name.strip().strip('"')
        if name:
            r = _sql(vm, f'select count(*) from "{name}";')
            counts[name] = (r.get("stdout") or "").splitlines()[-1:] or r
    manifest["sql_row_counts"] = counts
    write()
    return manifest


def run_snapshot(settings: Settings, jobs: int = 8) -> Path:
    client = HarnessServiceClientSync(settings.bitgn_url)
    run = client.start_run(StartRunRequest(name=RUN_NAME, benchmark_id=settings.benchmark_id,
                                           api_key=settings.bitgn_api_key))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    root = RUNS_DIR / f"{stamp}__{run.run_id}__snapshot"
    (root / "snapshots").mkdir(parents=True, exist_ok=True)
    print(f"run_id={run.run_id} snapshot to {root}")
    tasks: dict[str, dict] = {}
    lock = threading.Lock()

    def play(trial_id: str) -> None:
        bitgn = HarnessServiceClientSync(settings.bitgn_url)
        t = bitgn.start_trial(StartTrialRequest(trial_id=trial_id))
        out = root / "snapshots" / t.task_id
        out.mkdir(parents=True, exist_ok=True)
        (out / "instruction.txt").write_text(t.instruction)
        vm = EcomRuntimeClientSync(t.harness_url)
        info = {"trial_id": t.trial_id, "instruction": t.instruction}
        try:
            m = snapshot_workspace(vm, out)
            info.update(files=len(m["files"]), dirs=len(m["dirs"]), sampled=m["sampled_dirs"].keys().__len__(),
                        errors=len(m["errors"]))
        except Exception as exc:  # keep going; record what broke
            info["exception"] = repr(exc)
        try:
            vm.answer(AnswerRequest(message="Workspace snapshot only; no action taken.",
                                    outcome=Outcome.OUTCOME_NONE_CLARIFICATION))
        except ConnectError as exc:
            info["answer_error"] = _err(exc)
        bitgn.end_trial(EndTrialRequest(trial_id=t.trial_id))
        with lock:
            tasks[t.task_id] = info
            print(f"[{len(tasks)}] {t.task_id}: files={info.get('files')} errors={info.get('errors')} "
                  f"{info.get('exception', '')}", flush=True)

    try:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            for fut in [pool.submit(play, tid) for tid in run.trial_ids]:
                fut.result()
    finally:
        result = client.submit_run(SubmitRunRequest(run_id=run.run_id, force=True))
        summary = {"run_id": run.run_id, "benchmark_id": settings.benchmark_id,
                   "score_not_meaningful": result.score if result.score_available else None, "tasks": tasks}
        (root / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    return root
