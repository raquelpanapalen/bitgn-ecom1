---
id: 3
title: Baseline runs
labels: wayfinder:task
parent: 1
blocked_by: []
assignee:
status: open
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
