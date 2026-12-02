---
id: 6
title: Where are points lost?
labels: wayfinder:research
parent: 1
blocked_by: [3, 5]
assignee: raquel
status: open
---

## Question

Across the baseline DEV traces (`runs/`), which failure classes cost the most points, and which can code catch?

- Classify every failed trial from score detail and trace: wrong outcome, missing or extra refs, wrong answer
  format, wrong or missing action, wrong authority source, injection followed, step limit or no answer, wrong
  SQL or truncated results.
- Per class: points lost per run, tasks affected, whether it is deterministic or flips between runs, and
  whether it is code-catchable (pac1 strategy) or needs a judgement rule.
- Compare luna to terra only briefly: the baseline showed that terra gives up early with `ERR_INTERNAL`, a loop
  failure of its own (see [Baseline runs](0003-baseline-runs.md)). Use the three luna runs and the
  [per-task asset](assets/baseline-runs.md).
