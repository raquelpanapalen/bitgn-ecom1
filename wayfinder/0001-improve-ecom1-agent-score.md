---
id: 1
title: Improve the ECOM1 agent score
labels: wayfinder:map
status: open
---

## Destination

A ranked **improvement spec** for a `gpt-6-luna` agent in a tight harness, aiming for
**at least 95% on ECOM1 PROD** at the lowest cost. Each change is tied to a failure class
measured in DEV traces, with expected gain and cost, and is meant to generalise to unseen
workspaces. The experiments that test the spec are run inside this map.

## Notes

- Domain: BitGN ECOM1 benchmark (ecommerce operations runtime: file-shaped workspace,
  `/bin` action tools, `/bin/sql`). Task groups are in the [DEV task inventory](assets/dev-task-inventory.md).
  Sister effort: `../bitgn-pac1` (PAC1 map, technical report, experiment log): its results are
  evidence, not a template, because the runtime and the tasks differ.
- Skills: `grilling` + `domain-modeling` for grilling tickets, `research` for research tickets.
- **Charting decisions (user, 2026-11-27):**
  - Destination: spec first, then experiments run inside this map (as pac1 ended up).
  - Start from the ECOM sample loop (already ported and recorded in `src/ecom1/agent/sample.py`), measure it,
    then a ticket decides which pac1 mechanisms port to ECOM.
  - Agent model `gpt-6-luna`; `gpt-6.1-terra` is a reference only. Target **≥95% PROD**.
  - Budget **$30** of model spend. Stop and ask only if a run costs far more than estimated or the budget would be exceeded.
  - **Update (user, 2026-12-02): the OpenAI account was out of credits and was topped up with only $10.** That balance
    is the hard limit from here (about 25–40 full DEV runs). Prefer screening on DEV; PROD runs only for kept candidates.
  - **PROD held out:** totals only until DEV is consistently high with general rules; then PROD per-task
    feedback guides generalisation. **Update (user, 2026-12-02):** "check also the results from PROD and see why it's
    failing or if we're hardcoding stuff, we need to keep it general": PROD per-task results may be read for diagnosis;
    fixes must stay general (no rule keyed to a PROD or DEV instance).
- **General rules only** (carried over from pac1's main lesson): no rules keyed to a DEV task, its hint or
  its instance values. ECOM regenerates instances per run (other products, baskets and stores under the same
  task id), so instance-tuned rules fail anyway.
- **Three metrics (user, 2026-12-02): best accuracy, lowest cost, fastest.** Every experiment reports DEV score, $ per run
  and time (wall clock per run and mean seconds per trial). Code paths are preferred because they win on all three.
- **Code first, decisions for classification (user, 2026-12-02):** "do as much as possible with code, not LLM; if we need
  classification decisions, use luna decisions instead of a normal luna agent loop or tool". Structure like pac1's core
  (Pydantic AI). Decisions API: `client.decisions.create(model="gpt-6-luna", input=..., questions=[predicate|choice|score])`,
  up to 400 questions per call, input tokens only (~300 tokens, ~5 s per call).
- **Autonomous experiment loop (user, 2026-12-02):** "don't ask me anything related to further experiments". Two
  sessions in a herdr tab build, run and analyse experiments in parallel until results are good; grilling tickets on
  experiment design are decided by the agent and marked as delegated. Log: [experiment log](assets/experiment-log.md).
- **Groundwork and experiments allowed:** task tickets that gather data (workspace snapshot, baseline runs)
  and experiment tickets are executed in this map. Everything else is a decision.
- Tracker: local markdown, see [README](README.md). Frontier: `uv run python wayfinder/frontier.py`.

## Decisions so far

<!-- one line per closed ticket -->

- Setup (charting, 2026-11-27): the `ecom1` package runs the ECOM sample loop on the pac1 harness and recorder
  (`uv run ecom1 run`, `uv run ecom1 tasks`). `connectrpc` is pinned to 0.10.1 because the generated SDK fails on 0.13.
  A smoke run of t01 on luna scored 1.00 for $0.0014 (run-22xHgahDskEAR3rnR8q7M8Nz3).
- [How do the best public ECOM1 agents work?](0004-best-public-ecom1-agents.md): blind Hall of Fame top 85.7, live PROD
  99.1 (luna rows 91–95); refs decide most scores and over-citing fails (unlike pac1); code checks beat prompt rules;
  SQL is unreliable on PROD; DEV predicts PROD poorly and PROD layout differs.
- [What answer contract does the harness enforce in code?](0010-answer-contract-in-code.md): code owns outcome,
  answer tokens and refs (guarded verdicts, workspace yes/no tokens, refs added/dropped by what the answer rests on);
  the model proposes content. E8: DEV 96.0, PROD 94.1.
- [Snapshot a DEV workspace](0002-snapshot-a-dev-workspace.md): docs and AGENTS.MD identical in all tasks; four
  size-and-date worlds; every SQL record has a `/proc` file (`record_path`), inventory only in SQL; action tools enforce no policy;
  SQL incidents are real; no `context` RPC ([inventory](assets/workspace-inventory.md)).
- [What can the ECOM runtime do that the sample ignores?](0005-unused-ecom-runtime-capabilities.md): refs from
  `record_path`/runtime paths, cite only what the answer rests on plus applied policies; dated addenda override policies
  per seed; decision policies are concrete enough to check in code; sample caps search at 20 and never answers at the
  step limit; SQL incidents need content-based discovery.
- [Baseline runs](0003-baseline-runs.md): sample on luna scores 29.7/39.9/42.5% DEV (mean 37.4, spread 12.8 points)
  and 33.9% PROD, at ~$0.20 per DEV run; 8 tasks always pass, 22 always fail; no step-limit endings; missing refs and
  wrong outcomes lead; terra quits early with `ERR_INTERNAL` (3.6%) under the sample prompt.
- [Where are points lost?](0006-where-points-are-lost.md): 34.5 points lost per DEV run, about 21 of them code-catchable;
  biggest is premature give-up (7/run, `ERR_INTERNAL` never scores), then answer shape (~10/run: requested pattern,
  `<YES>`, non-file refs, `security.md` on denials); repeat losses need judgement (staff authority, fraud review).
- [Probe the action tools and runtime limits](0009-probe-action-tools-and-runtime-limits.md): action tools enforce no
  policy (only `recover-3ds` refuses `3ds-status1`); SQL is stale after actions and cut at 100 rows; `search` limit 0 is
  unlimited; `find` is exact-name; `record_path` always passes `stat` ([asset](assets/runtime-probe.md)).
- [Which pac1 mechanisms port to ECOM?](0007-what-ports-from-pac1.md) (user direction): Pydantic AI core; code decides
  every computable policy via guarded action tools; decisions API for classification; no "cite everything read".
- Large-catalogue work (fog, graduated by E4's PROD diagnosis): PROD has **no working SQL** and a **different, varying
  `/proc` layout**; the agent needs a file-first data layer that discovers the layout ([experiment log](assets/experiment-log.md)).
- Workspace independence (user direction 2026-12-02: "an abstraction where no matter the structure it works"): the
  agent learns each workspace at run time: record kinds from fields and ids by exact file name (`agent/data`), every
  policy number, command and answer convention from that workspace's docs and AGENTS.MD (`policy/config`), SQL optional.
  PROD 53.1 → 65.7 (E5) → 81.8 (E6); DEV unchanged ~88 ([experiment log](assets/experiment-log.md)).
- [When is a change a real improvement on ECOM?](0008-real-improvement-test.md) (delegated): 2 DEV runs per candidate,
  keep at ≥ +5 pp over the best mean (3rd run decides in between); PROD totals from a 75% DEV mean on; general rules only.

## Not yet specified

- **Authority and trust in ECOM:** which sources decide (docs hierarchy: "smallest dedicated decision policy
  first", readme chain of command, stale catalogue JSON vs SQL, support notes, store-desk handbooks, addenda),
  and which content is untrusted (instructions, uploads, payment notes). Likely the ECOM counterpart of pac1's
  outcome policy, once the snapshot and the failure analysis show how authority is graded. The failure analysis
  found the costly side is **over-refusal**, not injection: staff roles (a `discount_manager`, an employee reading a
  payment) were judged by the customer-ownership rule, and luna denies in 11 trials per run. No injection was followed.
- **Fraud review method:** three fraud-review tasks fail in every run because luna has no method (what to examine,
  what counts as a false positive, how to total recovered amounts). Needs a general procedure, probably from the
  payments docs; may graduate after "Which pac1 mechanisms port to ECOM?" sets the strategy.
- **Side-effect control:** whether pac1-style staging has any ECOM counterpart when side effects are irreversible
  tool calls (a policy gate in code before each action?). The probe showed the tools enforce nothing, so every policy
  check is the agent's; the baseline never ran an action wrongly (no wrong action in 165 trials), so this is a
  safeguard question for when the loop gets more aggressive.
- **Runtime-tool incidents:** the "OS/tooling incidents" workaround policy, and the `/bin/claude` and
  `/bin/codex` tools ("use claude CI to help").
- **Model choice beyond luna**, if luna's ceiling shows up below the target. Terra is no ceiling yet: under the
  sample prompt it gives up after 2–3 steps with `ERR_INTERNAL`, so it can only be judged in an improved loop.

## Out of scope

- Non-OpenAI models (carried over from pac1; user decision).
- Human-in-the-loop during a run (forbidden by the rules).
- ECOM2 (Jan 2027): a separate effort if wanted.
