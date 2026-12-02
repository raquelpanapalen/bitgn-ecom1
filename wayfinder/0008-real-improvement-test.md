---
id: 8
title: When is a change a real improvement on ECOM?
labels: wayfinder:grilling
parent: 1
blocked_by: [3]
assignee: raquel
status: closed
---

## Question

How many DEV and PROD runs does an experiment need before a change is kept or rejected, given the baseline
variance? Instances are regenerated per run, so run-to-run noise may be larger than on pac1
(pac1 settled on exactly 2 DEV + 2 PROD runs per experiment).

## Resolution

Decided by the agent on 2026-12-02. The user delegated all experiment decisions ("don't ask me anything related to
further experiments"), so this grilling was not held live.

The baseline luna DEV runs were 29.7, 39.9 and 42.5% (mean 37.4, run-to-run SD **≈6.8 pp**); many tasks flip, and
instances are regenerated each run. Rules:

1. **Screening: 2 full DEV runs per candidate** (luna, `-j 8`, about $0.2–0.5 each). Compare the mean with the
   current best mean, using `uv run ecom1 compare`.
2. **Keep** when the 2-run mean is ≥ 5 pp above the current best and no task that passed in every run of the best
   fails in both new runs. **Reject** when the mean is ≤ the best. **In between: a 3rd run decides** (keep on a
   3-run mean ≥ +3 pp).
3. **Diagnosis before the next change:** classify the failed trials of the kept candidate from their traces (the
   classes in "Where are points lost?"), so each experiment targets the largest remaining class.
4. **PROD (totals only)** once a candidate's DEV mean is ≥ 75%, and then for every kept candidate. A DEV gain that
   doesn't show on PROD (within ~7 pp) is treated as overfitting and the rule behind it is re-examined.
5. **PROD per-task feedback** opens only when DEV is consistently ≥ 90% with general rules (map Notes).
6. **General rules only:** every change is checked against "would this be right on an unseen workspace?" Rules keyed to
   a task id, a hint or instance values are rejected without a run.

Results are logged in the [experiment log](assets/experiment-log.md).
