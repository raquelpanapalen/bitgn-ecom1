# ECOM1 agent: luna proposes, code decides

An agent for the [BitGN ECOM1](https://bitgn.com/challenge/ecom) benchmark, built on `gpt-6-luna` (OpenAI's
cheapest model) and [Pydantic AI](https://ai.pydantic.dev/). Sister project of
[bitgn-pac1](https://github.com/raquelpanapalen/bitgn-pac1): the same harness and way of working, applied to an
ecommerce back office.

The idea in one line: **the model proposes, code decides.** Everything the grader checks (the outcome, the exact
answer value, which records are cited, which actions run) is decided or verified in code, from the workspace's own
policy documents. The model reads, judges and proposes.

| | DEV (55 tasks) | PROD (100 tasks) | Cost per run |
|---|---|---|---|
| BitGN sample agent, `gpt-6-luna` | 37.4% | 33.9% | $0.20 DEV |
| This agent, first PROD check (E4) | 82.2% | 53.1% | $0.23 PROD |
| **This agent, kept code E14–E21** | **96.6%** over 16 runs (one perfect 55/55) | **97.1%** over 8 runs (95.9–99.1) | **$0.15 DEV · $0.16 PROD** |
| This agent, latest run (E21) | 98.2% · 97.0% | **99.1%**: only dispatch lost | $0.15 DEV · $0.16 PROD |

A 100-task PROD run takes about 4 minutes with 8 trials in parallel (about 18 s per trial). Every run is traceable to
a BitGN run id in [docs/experiments.md](docs/experiments.md). The first PROD check (E4) is the number comparable with
blind entries; since then, PROD per-task feedback has guided the fixes, which were kept general (no task ids, folder
names or instance values from the benchmark). On the live boards (checked 2026-12-06) the agent was **4th on PROD** with
98.7 after 17 submissions, and E21's 99.1 then matched the 2nd and 3rd entries (99.1, after 231 and 1,074
submissions); it is **1st on DEV** (55/55, the fastest perfect score).

## Contents

- [What ECOM1 is](#what-ecom1-is)
- [How the agent works](#how-the-agent-works)
- [Quick start](#quick-start)
- [Repository map](#repository-map)
- [Documentation](#documentation)
- [How we work](#how-we-work)

## What ECOM1 is

Each trial drops the agent into a fresh workspace of a power-tools retailer: policy documents under `/docs`,
catalogue, stores, customers, staff, baskets, payments and returns as JSON records under `/proc`, action tools under
`/bin` (checkout, discount, payments, refunds, account recovery) and a SQL projection. The agent gets one
instruction ("apply the maximum damaged_packaging discount to basket-0013", "how many of these have 3 or more ready
today at Graz Jakomini?", "review the archived payment export for fraud") and is graded deterministically on:

- **outcome:** done, denied for security, needs clarification, unsupported, or internal error;
- **answer value:** the exact string asked for, in the workspace's format (`<COUNT:3>`, `<YES>`, `ja`, a TSV table);
- **references:** the records the answer rests on, and no others; over-citing fails;
- **side effects:** which actions ran.

DEV and PROD differ: on PROD, SQL is down in every trial and the `/proc` layout, field names and role names vary per
trial. More in [the technical report, §1–2](docs/technical-report.md#1-the-benchmark).

## How the agent works

```mermaid
flowchart LR
    T[task] --> B[bootstrap<br/>tree · AGENTS.MD · date · identity]
    T --> I{injection screen<br/>markers in code}
    B --> M[gpt-6-luna<br/>tool loop]
    I --> M
    M -- reads --> W[(live workspace)]
    M -- products · stock · fraud · dispatch --> C[computed in code]
    M -- actions --> G{policy guard<br/>rules from /docs}
    G -- allowed --> X["/bin action"]
    G -- refused: outcome + refs --> M
    M --> A[final answer]
    A --> K{answer gates<br/>in code}
    K -- send back once --> M
    K -- OK --> R[answer to BitGN<br/>outcome · format · refs by code]
```

- **Learns each workspace at run time.** Records are found by id and classified by their fields, never by path;
  every threshold, cap, reason code, command and answer convention is read from that workspace's `/docs` and
  `AGENTS.MD`. SQL is optional.
- **Policies decided in code before any action.** The `/bin` action tools enforce nothing, so every action goes
  through a guarded tool that checks ownership, roles, status, stock, caps, attempts and dated updates, then runs the
  command or returns the outcome to report.
- **The answer contract in code.** Code applies the requested format and the workspace's yes/no tokens, and decides
  the references: the policy docs applied, the acted-on record and its links; never other customers' records,
  ruled-out candidates or zero-stock products.
- **Analyses in code.** Product descriptions, same-day stock, fraud review, dispatch plans and crosslist reports are
  computed, not reasoned.
- **Injection screened in code.** Unambiguous markers decide in code; weak cues go to one luna decisions-API
  predicate. Each marker is replayed over every recorded task text before it ships.
- **Always a deliberate answer.** Runtime calls time out, trials have a budget, and a stopped loop still reports.
- **A short written policy for judgement.** [`prompts/agent.md`](src/ecom1/prompts/agent.md) covers routing,
  identity, outcomes, citing and product judgement, worded to hold in any workspace.

Design decisions and the evidence behind them: [technical report §4](docs/technical-report.md#4-design-decisions-and-why).

## Quick start

Requires Python 3.14 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

Create `.env` in the project root (gitignored):

```
BITGN_API_KEY=...
OPENAI_API_KEY=...
BENCHMARK_ID=bitgn/ecom1-dev   # optional, DEV is the default
MODEL_ID=gpt-6-luna            # optional, gpt-6-luna is the default
```

Run:

```bash
uv run ecom1 tasks                       # task list (no run, no model calls); --prod for PROD
uv run ecom1 run t01                     # one task, verbose
uv run ecom1 run -j 8                    # full DEV run (55 tasks), 8 trials in parallel
uv run ecom1 run -j 8 --prod             # full PROD run (100 tasks)
uv run ecom1 run -j 8 --label E21-a      # tag the run directory for the experiment log
uv run ecom1 run -j 8 --agent sample     # the BitGN sample loop (baseline)
uv run ecom1 compare <run> <run> --totals   # score, cost, time
uv run ecom1 classify <run>              # failure classes of a DEV run; --trial tNN dumps one trace
uv run ecom1 snapshot | probe            # model-free workspace dump / runtime probe
make test                                # offline tests, no API calls
```

Each run is recorded under `runs/<timestamp>__<run_id>__<label>/` (gitignored): a `summary.json` with scores,
tokens and cost, and per trial a JSONL event log plus BitGN's server view. Runs appear on BitGN as
`@raquelpanapalen <model>+ecom1-main`.

## Repository map

```
src/ecom1/
  cli.py, config.py, errors.py   entry point; settings from env / .env; out-of-credits stop
  runner/                        BitGN run and trial lifecycle, per-run records, token prices, agent registry
  prompts/agent.md               the agent's written policy (sample.md: the sample's prompt)
  agent/
    trial.py                     one trial: bootstrap, injection screen, solve, report_now, answer
    build.py, prompt.py          Pydantic AI agent assembly
    runtime.py                   TimedRuntime: timeouts and retries around the BitGN runtime
    deps.py, hooks.py, settings.py   per-trial state; guards around model calls; limits
    data/                        layout-independent records: kind from fields, find by id, field aliases
    policy/
      config.py                  the workspace's numbers, commands and conventions, read from its docs
      facts.py, rules.py, guard.py   facts per action, policy rules, Verdict
      injection.py               injection markers in code, weak cues to the decisions API
    catalog.py                   product descriptions resolved to exact variants
    fraud.py, dispatch.py, crosslist.py   analyses computed in code
    tools/                       read, catalogue and stock, guarded actions, analyses
    answer/                      answer gates, answer format, the BitGN request (refs by code)
  llm/decisions.py               the luna decisions API (predicates and choices)
  analysis/                      compare runs; classify failures from traces
  diagnostics/                   model-free snapshot and runtime probe
  baselines/                     the BitGN sample loop and a prompt-only variant
tests/                           offline tests, mirroring src/ (no API calls)
docs/                            technical report, every experiment, architecture write-up
wayfinder/                       decision map, research and design tickets, experiment log
GLOSSARY.md                      domain vocabulary
```

## Documentation

| Read this | For |
|---|---|
| [docs/technical-report.md](docs/technical-report.md) | the benchmark, the workspace and record schema, the architecture, every design decision and the evidence behind it |
| [docs/experiments.md](docs/experiments.md) | every experiment: what changed, the runs (with BitGN run ids), the result and the verdict |
| [docs/bitgn-architectures/](docs/bitgn-architectures/qwCiGj_luna-proposes-code-decides-ecom1.md) | the short architecture write-up for the BitGN architectures collection |
| [wayfinder/assets/experiment-log.md](wayfinder/assets/experiment-log.md) | the same experiments as one compact table |
| [wayfinder/0001-improve-ecom1-agent-score.md](wayfinder/0001-improve-ecom1-agent-score.md) | the decision map: destination, constraints, one line per closed ticket |
| [wayfinder/](wayfinder/README.md) | the tickets behind the design: published agents, runtime capabilities, where points are lost, what ports from PAC1 |
| [GLOSSARY.md](GLOSSARY.md) | the terms used throughout (trial, outcome, refs, verdict, dated update, …) |

## How we work

- **Measure before keeping anything.** The same code moves ±2–4 points between DEV runs and ±1–3 between PROD runs,
  because instances are regenerated. Every candidate gets two DEV runs and one PROD run from a worktree pinned to its
  commit.
- **Read the failure, then fix the class.** Every lost point is read in its trial trace next to the grader's reason.
  A fix must be a rule that holds in an unseen workspace, and it is replayed over every recorded task text (up to
  2,921) to show it changes only its class.
- **Code where it can be computed, a short rule where it needs judgement.** Policies, refs, stock, fraud and
  dispatch are code; which variant a free-text description means stays with the model.
- **Two sessions in parallel.** One owns the prompt, policy rules, catalogue and analysis; the other owns the core,
  tools and answer checks. Each commits only its own paths.

Lessons and the full trail: [docs/experiments.md](docs/experiments.md#lessons).

## Acknowledgements

Started from the ECOM sample in [bitgn/sample-agents](https://github.com/bitgn/sample-agents); harness and recorder
from [bitgn-pac1](https://github.com/raquelpanapalen/bitgn-pac1).
