"""BitGN control plane: start a run, play each trial, submit, report scores."""

import textwrap
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor

from bitgn.harness_connect import HarnessServiceClientSync
from bitgn.harness_pb2 import (
    TRIAL_STATE_DONE,
    EndTrialRequest,
    EvalPolicy,
    GetBenchmarkRequest,
    GetRunRequest,
    GetTrialRequest,
    StartRunRequest,
    StartTrialRequest,
    StatusRequest,
    SubmitRunRequest,
)
from connectrpc.errors import ConnectError
from google.protobuf.json_format import MessageToDict

from ecom1 import term
from ecom1.runner.agents import get_agent
from ecom1.config import Settings
from ecom1.errors import OutOfCredits
from ecom1.runner.recorder import RunRecorder

RUN_NAME = "@raquelpanapalen {model}+ecom1-{agent}"  # shown on BitGN for every run


def _print_results(result, played: set[str]) -> None:
    if not result.score_available:
        print(f"\n{term.RED}Score is not available. Results are sealed and will be revealed later{term.CLR}\n")
        return

    if played and len(played) < len(result.trials):
        print(f"FINAL SCORE: {result.score:0.2f} (filtered run: only {len(played)} of "
              f"{len(result.trials)} trials played, so this total is not meaningful)")
    else:
        print(f"FINAL SCORE: {result.score:0.2f}")
    for t in result.trials:
        if t.task_id not in played:
            continue
        style = term.GREEN if t.score == 1 else term.RED
        explain = "\n" + textwrap.indent("\n".join(t.score_detail), "  ") + "\n"
        print(f"- {t.task_id}: {style}Score: {t.score:0.2f}{term.CLR}{explain}".strip("\n "))


def _trials_to_play(client, run, task_filter: list[str]) -> list[tuple[str, str | None]]:
    """(trial_id, task_id) pairs to play. Uses GetRun so filtered-out trials are never started."""
    if not task_filter:
        return [(tid, None) for tid in run.trial_ids]
    heads = client.get_run(GetRunRequest(run_id=run.run_id)).trials
    if heads and all(h.task_id for h in heads):
        return [(h.trial_id, h.task_id) for h in heads if h.task_id in task_filter]
    # Task ids unknown until a trial starts: fall back to starting each trial.
    return [(tid, None) for tid in run.trial_ids]


def _fetch_server_trial(client, trial_id: str) -> dict:
    """GetTrial with all log pages merged."""
    pages, cursor = [], 0
    while True:
        resp = client.get_trial(GetTrialRequest(trial_id=trial_id, cursor=cursor))
        pages.append(resp)
        if not resp.next_cursor or resp.next_cursor == cursor:
            break
        cursor = resp.next_cursor
    first = MessageToDict(pages[-1], preserving_proto_field_name=True)
    first["logs"] = [MessageToDict(l, preserving_proto_field_name=True) for p in pages for l in p.logs]
    first.pop("next_cursor", None)
    return first


def list_tasks(settings: Settings) -> None:
    """Markdown table of the benchmark's tasks: id, hint, instruction preview."""
    bench = HarnessServiceClientSync(settings.bitgn_url).get_benchmark(
        GetBenchmarkRequest(benchmark_id=settings.benchmark_id))
    print(f"# {bench.benchmark_id}: {len(bench.tasks)} tasks\n\n> {bench.description}\n")
    print("| Task | Hint | Instruction preview |\n|---|---|---|")
    for t in bench.tasks:
        cell = lambda s: s.replace("|", "\\|").replace("\n", " ")
        print(f"| {t.task_id} | {cell(t.hint)} | {cell(t.preview)} |")


def run_benchmark(settings: Settings, task_filter: list[str], jobs: int = 1) -> None:
    agent = get_agent(settings.agent)
    client = HarnessServiceClientSync(settings.bitgn_url)

    print("Connecting to BitGN", client.status(StatusRequest()))
    bench = client.get_benchmark(GetBenchmarkRequest(benchmark_id=settings.benchmark_id))
    print(
        f"{EvalPolicy.Name(bench.policy)} benchmark: {bench.benchmark_id} "
        f"with {len(bench.tasks)} tasks.\n{term.GREEN}{bench.description}{term.CLR}"
    )

    run = client.start_run(StartRunRequest(
        name=RUN_NAME.format(model=settings.model_id, agent=settings.agent),
        benchmark_id=settings.benchmark_id,
        api_key=settings.bitgn_api_key,
    ))
    rec = RunRecorder(run.run_id, settings.benchmark_id, settings.model_id,
                      agent.system_prompt(settings.hint), task_filter, effort=settings.effort,
                      agent=settings.agent, label=settings.label)
    print(f"run_id={run.run_id} recording to {rec.dir}")

    played: dict[str, str] = {}  # task_id -> trial_id
    lock = threading.Lock()
    verbose = jobs <= 1
    stop = threading.Event()  # set on OutOfCredits: trials not yet started are skipped

    def play(trial_id: str) -> None:
        if stop.is_set():
            return
        # One BitGN client per thread; connect clients are not documented as thread-safe.
        bitgn = client if verbose else HarnessServiceClientSync(settings.bitgn_url)
        t = bitgn.start_trial(StartTrialRequest(trial_id=trial_id))
        if task_filter and t.task_id not in task_filter:
            return  # fallback path only: trial was started to learn its task id
        if verbose:
            print(f"{'=' * 30} Starting task: {t.task_id} {'=' * 30}")
            print(f"{term.BLUE}{t.instruction}{term.CLR}\n{'-' * 80}")
        trial = rec.trial(t.task_id, t.trial_id, t.instruction)
        with lock:
            played[t.task_id] = t.trial_id

        out_of_credits = None
        try:
            agent.run_agent(settings.model_id, t.harness_url, t.instruction, trial, settings.hint, verbose=verbose,
                      effort=settings.effort)
        except OutOfCredits as exc:
            stop.set()
            out_of_credits = exc
        except Exception as exc:
            if verbose:
                print(exc)
            trial.finish("exception", error=repr(exc), traceback=traceback.format_exc())

        end = bitgn.end_trial(EndTrialRequest(trial_id=t.trial_id))
        trial.event("end_trial", response=end)
        rec.write_summary()
        if out_of_credits is not None:
            raise out_of_credits
        if not verbose:
            s = trial.stats
            with lock:
                n = len(rec.trials)
            print(f"[{n}] {t.task_id}: {s['end_reason']} {s['outcome'] or '-'} "
                  f"steps={s['steps']} {s.get('duration_sec', 0):.0f}s ${s['cost_usd']:.4f}", flush=True)

    aborted: OutOfCredits | None = None
    try:
        to_play = _trials_to_play(client, run, task_filter)
        if verbose or (task_filter and any(task is None for _, task in to_play)):
            for trial_id, known_task in to_play:
                if known_task is None and task_filter and len(played) == len(task_filter):
                    break
                play(trial_id)
        else:
            with ThreadPoolExecutor(max_workers=jobs) as pool:
                for fut in [pool.submit(play, tid) for tid, _ in to_play]:
                    fut.result()
    except OutOfCredits as exc:
        aborted = exc
    finally:
        if aborted is None:
            _submit_and_report(client, run, rec, played)
    if aborted is not None:
        rec.meta["end"] = "out_of_credits"
        rec.meta["error"] = str(aborted)
        rec.write_summary()
        print(f"\n{term.RED}NOT SUBMITTED: out of credits ({aborted}). Run {run.run_id} left open; "
              f"its trials measure nothing.{term.CLR}\n  -> {rec.dir}")
        raise SystemExit(1)


def _submit_and_report(client, run, rec: RunRecorder, played: dict[str, str]) -> None:
    """Submit the run, save the server view of each played trial, print scores and cost."""
    print(f"\n{term.GREEN}>>>> Submitting run... <<<<{term.CLR}")
    result = client.submit_run(SubmitRunRequest(run_id=run.run_id, force=True))
    rec.write_summary(result)
    for task_id, trial_id in played.items():
        view = {}
        try:
            view["after_submit"] = _fetch_server_trial(client, trial_id)
        except ConnectError as exc:
            view["after_submit_error"] = f"{exc.code}: {exc.message}"
        rec.save_server_trial(task_id, view)
    _print_results(result, set(played))
    cost = sum(t["cost_usd"] for t in rec.trials.values())
    print(f"cost ${cost:.4f}  ->  {rec.dir}")
