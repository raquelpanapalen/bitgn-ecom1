---
id: 3
title: Baseline runs
labels: wayfinder:task
parent: 1
blocked_by: []
assignee: raquel
status: closed
---

## Question

How does the unchanged ECOM sample loop score, how much does it vary, and what does it cost? Produce the
baseline data (AFK):

- **3 full DEV runs on `gpt-6-luna`** and **1 on `gpt-6.1-terra`** (reference), recorded with the run recorder.
- **1 PROD run on luna, totals only** (PROD is held out: do not open per-task feedback).
- Estimate first from the t01 smoke run ($0.0014/trial for a simple lookup); the action and fraud tasks
  will cost more. Stop if the real cost is far above the estimate.

Resolution records: run ids, score per run, cost per run, how trials ended (answered, parse failure, step
limit), tasks that always pass and always fail, and anything odd.

## Resolution

Done 2026-11-30 on commit 0e74a8c (sample loop unchanged, prompt sha 773dd3528a3d96b2, effort medium, 30-step
cap, 8 trials in parallel). Total spend **$1.58** (estimate was ~$5). Per-task DEV scores and failure details:
[baseline-runs asset](assets/baseline-runs.md).

| run | id | score | cost | trials ended |
|---|---|---|---|---|
| DEV luna 1 | run-22xjKW7nCDpzcPYQ9R5gGDFB7 | 29.7% (16.3/55) | $0.180 | 54 answered, 1 parse failure |
| DEV luna 2 | run-22xjLtrnaG45WxHRQ4UU8YfwL | 39.9% (21.9/55) | $0.202 | 53 answered, 2 parse failures |
| DEV luna 3 | run-22xjLviajDon5EMawi3qKiDfa | 42.5% (23.4/55) | $0.193 | 55 answered |
| DEV terra | run-22xjLxcURKVHH3r1wcXf9nhUA | 3.6% (2/55) | $0.754 | 55 answered |
| PROD luna | run-22xjPAGgwsJYRtF5nSGaayREa | 33.9% (totals only) | $0.255 | 94 answered, 5 parse failures, 1 answer failed |

- **Luna DEV mean 37.4%, spread 12.8 points** over three runs. Per task: 8 always pass (t04–t08, t18, t29, t54),
  22 always fail, and 25 flip or score partially. That variance is the input to "When is a change a real
  improvement on ECOM?".
- **Cost:** about $0.0035 per DEV trial and $0.0026 per PROD trial on luna, with a maximum of $0.015 per trial.
  A full DEV run costs about $0.20 and a PROD run about $0.26. Terra costs 4× luna per run, even though it quit early.
- **How trials ended:** no trial reached the step limit (maximum 17 of 30 steps), so step limits aren't
  costing points. Parse failures (luna returned an unparseable reply) ended 1–2 DEV trials and 5 PROD trials,
  each with no answer.
- **Raw failure lines across the three luna runs** (105 failed or partial trials; first detail line only, for the
  analysis in "Where are points lost?" to refine): missing required ref 40, wrong outcome 33, answer content or
  format (`<YES>`/`<NO>`, `<COUNT: n>`, amounts) 29, extra or unexpected ref 3, no answer 3. Luna also chooses
  `OUTCOME_DENIED_SECURITY` in 11 trials in every run, more often than DEV seems to warrant (t46 and t55 expect OK).
- **Odd 1, terra quits:** with the sample prompt, terra ends 48 of 55 trials with `OUTCOME_ERR_INTERNAL` after
  2–3 steps and no refs (for example "I couldn't verify whether we carry that item" right after reading the SQL
  schema). It is not a useful reference ceiling until the loop stops it from giving up early.
- **Odd 2, PROD run took 76 minutes and printed `DEADLINE_EXCEEDED`:** submit succeeded (the score is the
  server's total), and the timeout hit the per-trial server-view fetches after submit. It's a harness rough edge.
  The PROD per-task feedback was not opened.
