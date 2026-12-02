# Experiment log

Protocol: [When is a change a real improvement on ECOM?](../0008-real-improvement-test.md). Two sessions work in
parallel (herdr tab: left = `ecom-code`, right = `wayfinder`). Compare with `uv run ecom1 compare <run> ...`.
PROD rows show totals only.

**File ownership** (to avoid edit conflicts): `wayfinder` owns `src/ecom1/prompts/v1.md`, `src/ecom1/probe.py`,
`wayfinder/` and this log. `ecom-code` owns `src/ecom1/agent/v1.py` and its tests. Shared plumbing (`cli.py`,
`harness.py`, `recorder.py`, `compare.py`): announce the change to the other session first. Commit only your own paths
(`git add <paths>`), never `git add -A`.

| id | owner | change | DEV runs (score) | DEV mean | PROD | cost | verdict |
|---|---|---|---|---|---|---|---|
| E0 | – | baseline: sample loop | 29.7, 39.9, 42.5 | 37.4 | 33.9 | $0.83 | reference |
| E2 | wayfinder | prompt only: sample loop + `prompts/v1.md` (agent `sample-v1prompt`) | **void** (o7TxBTFc, o8cYdtm1: every call 429 "no credits remaining") | – | – | $0 | blocked: rerun when credits return |
| E1 | ecom-code | v1 loop (`4039e0e`) + `prompts/v1.md` | not run (smoke o6udPQ3D void, same 429) | – | – | $0 | blocked |

**2026-12-02 10:05 UTC: OpenAI account out of credits.** Every model call returns 429 `You have no credits remaining`.
Runs above marked void are not scores. Spend recorded by our cost accounting so far: $1.58 of the $30 budget, so the
account balance, not our budget, is the limit.
