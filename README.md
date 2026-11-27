# ECOM1 agent

An agent for the [BitGN ECOM1](https://bitgn.com/start/ecom) benchmark: an ecommerce operations runtime
(PowerTools stores) with a file-shaped workspace, `/bin` action tools and `/bin/sql`. Sister project of
`../bitgn-pac1`; the same harness, recorder and way of working, applied to a different runtime.

Status: **baseline**. `src/ecom1/agent/sample.py` is the `bitgn/sample-agents` `ecom-py` loop, unchanged in
behaviour, and recorded. Improvements are planned in the [decision map](wayfinder/0001-improve-ecom1-agent-score.md).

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
uv run ecom1 tasks                 # DEV task list (no run, no model calls); --prod for PROD
uv run ecom1 run t01               # one task, verbose
uv run ecom1 run -j 8              # full DEV run (55 tasks), 8 trials in parallel
uv run ecom1 run -j 8 --prod       # full PROD run (100 tasks)
make test                          # offline tests
```

Each run is recorded under `runs/<timestamp>__<run_id>/` (gitignored): `summary.json` (scores, tokens, cost)
and per trial a JSONL event log plus BitGN's server view. Runs appear on BitGN as
`@raquelpanapalen <model>+ecom1-sample`.

## Layout

```
src/ecom1/
  cli.py, config.py     entry point; settings from env / .env
  harness.py            BitGN run and trial lifecycle, parallel trials, scoring, task list
  recorder.py           per-run records under runs/
  pricing.py            token prices for cost accounting
  prompts/system.md     the sample's system prompt
  agent/sample.py       baseline agent (ECOM sample loop)
wayfinder/              decision map and tickets (local markdown tracker)
GLOSSARY.md             domain vocabulary
```
