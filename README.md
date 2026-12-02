# ECOM1 agent

An agent for the [BitGN ECOM1](https://bitgn.com/start/ecom) benchmark: an ecommerce operations runtime
(PowerTools stores) with a file-shaped workspace, `/bin` action tools and `/bin/sql`. Sister project of
`../bitgn-pac1`; the same harness, recorder and way of working, applied to a different runtime.

Status: **experiments**. The main agent (`src/ecom1/agent/`) is a Pydantic AI core in pac1's structure where luna
proposes and code decides: decision policies are computed in code before any action tool runs, products are resolved
in code, and classification uses the luna decisions API. It scores 86% on DEV against the sample loop's 37%, and is
cheaper ($0.16 vs $0.19 per DEV run) and faster (24 s vs 34 s per trial). Plan and results: [decision map](wayfinder/0001-improve-ecom1-agent-score.md),
[experiment log](wayfinder/assets/experiment-log.md).

## Quick start

Requires Python 3.14 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

`.env` in the project root (gitignored):

```
BITGN_API_KEY=...
OPENAI_API_KEY=...
BENCHMARK_ID=bitgn/ecom1-dev   # optional, DEV is the default
MODEL_ID=gpt-6-luna            # optional, gpt-6-luna is the default
```

```bash
uv run ecom1 tasks                     # DEV task list (no run, no model calls); --prod for PROD
uv run ecom1 run t01                   # one task, verbose (main agent)
uv run ecom1 run -j 8                  # full DEV run (55 tasks), 8 trials in parallel
uv run ecom1 run -j 8 --agent sample   # the baseline sample loop (also: prompt-only)
uv run ecom1 run -j 8 --prod           # full PROD run (100 tasks; totals only, PROD is held out)
uv run ecom1 compare <run> <run>       # score, cost, time; per-task table for DEV runs
uv run ecom1 classify <run> <run>      # failure classes of DEV runs; --trial tNN dumps one trace
uv run ecom1 snapshot | probe          # model-free workspace dump / runtime probe
make test                              # offline tests
```

Each run is recorded under `runs/<timestamp>__<run_id>/` (gitignored): `summary.json` (scores, tokens, cost)
and per trial a JSONL event log plus BitGN's server view. Runs appear on BitGN as
`@raquelpanapalen <model>+ecom1-<agent>`. `--label` tags a run directory for the experiment log.

## Layout

```
src/ecom1/
  cli.py, config.py, errors.py   entry point; settings from env / .env; out-of-credits stop
  runner/        BitGN run and trial lifecycle (harness), per-run records (recorder), token prices, agent registry
  agent/         the main agent: luna proposes, code decides
    build.py, trial.py           Pydantic AI agent assembly; one trial end to end
    deps.py, hooks.py, settings.py   per-trial state; guards around model calls; limits
    tools/       read tools (incl. find_products) and guarded action tools
    answer/      answer checks (outcome gates, refs) and the requested answer format
    policy/      decision policies in code: facts (SQL + files), rules (checkout, discount, 3DS, refunds), guard
    catalog.py   product descriptions resolved in code
  baselines/     the ECOM sample loop, and the sample loop with another prompt (prompt-only)
  llm/           luna decisions API wrapper (classification, input tokens only)
  analysis/      compare runs; classify failures from traces
  diagnostics/   model-free snapshot and runtime probe
  prompts/       agent.md (main agent), sample.md (the sample's prompt)
tests/           mirrors src/: agent/, baselines/, runner/
wayfinder/       decision map, tickets and assets (local markdown tracker)
GLOSSARY.md      domain vocabulary
```
