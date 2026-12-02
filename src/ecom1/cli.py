"""Command-line entry point: `ecom1 run [TASK ...] [--prod] [--model MODEL]`, `ecom1 tasks [--prod]`."""

import argparse

from connectrpc.errors import ConnectError

from ecom1 import term
from ecom1.config import get_settings
from ecom1.harness import list_tasks, run_benchmark


def main() -> None:
    parser = argparse.ArgumentParser(prog="ecom1")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run the benchmark (all tasks, or the ones listed)")
    run.add_argument("tasks", nargs="*", help="task ids to run, e.g. t01 t03")
    run.add_argument("--prod", action="store_true", help="run against bitgn/ecom1-prod")
    run.add_argument("--model", help="model id (overrides MODEL_ID)")
    run.add_argument("--effort", choices=["high", "medium", "low", "none"],
                     help="starting reasoning effort (overrides REASONING_EFFORT; default medium)")
    run.add_argument("--agent", help="agent to run: sample (baseline) or v1 (overrides AGENT; default sample)")
    run.add_argument("--label", default="", help="experiment label, appended to the run directory name")
    run.add_argument("-j", "--jobs", type=int, default=1, help="trials to run in parallel (default 1, verbose)")

    tasks = sub.add_parser("tasks", help="print the benchmark's task list (no run, no model calls)")
    tasks.add_argument("--prod", action="store_true", help="list bitgn/ecom1-prod")

    snap = sub.add_parser("snapshot", help="model-free full run that dumps every workspace (score is meaningless)")
    snap.add_argument("--prod", action="store_true", help="snapshot bitgn/ecom1-prod")
    snap.add_argument("-j", "--jobs", type=int, default=8, help="trials in parallel (default 8)")

    cmp = sub.add_parser("compare", help="compare recorded runs (dir or unique substring); PROD shows totals only")
    cmp.add_argument("runs", nargs="+")
    cmp.add_argument("--totals", action="store_true", help="totals only, no per-task table")

    args = parser.parse_args()
    if args.command == "compare":
        from ecom1.compare import compare
        return compare(args.runs, tasks=not args.totals)
    if args.command == "snapshot":
        from ecom1.snapshot import run_snapshot
        return print(run_snapshot(get_settings(prod=args.prod), jobs=args.jobs))
    if args.command == "tasks":
        return list_tasks(get_settings(prod=args.prod))
    settings = get_settings(prod=args.prod, model=args.model, effort=args.effort, agent=args.agent, label=args.label)
    print(f"benchmark={settings.benchmark_id} agent={settings.agent} model={settings.model_id} effort={settings.effort}")

    try:
        run_benchmark(settings, args.tasks, jobs=args.jobs)
    except ConnectError as exc:
        print(f"{exc.code}: {exc.message}")
    except KeyboardInterrupt:
        print(f"{term.RED}Interrupted{term.CLR}")


if __name__ == "__main__":
    main()
