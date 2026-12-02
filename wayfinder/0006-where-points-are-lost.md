---
id: 6
title: Where are points lost?
labels: wayfinder:research
parent: 1
blocked_by: [3, 5]
assignee: raquel
status: closed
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

## Resolution

Findings: branch `research/where-points-are-lost` (commit `ae79ee2`), file `research/where-points-are-lost.md`. Read with
`git show research/where-points-are-lost:research/where-points-are-lost.md`. The findings read every one of the 108
luna trials that scored below 1.0 (101 at zero, 7 partial), from score detail and trace. They lose **34.5 points per
run** (38.7 / 33.1 / 31.6). PROD was not opened.

| class (root cause) | lost/run | code-catchable? |
|---|---|---|
| Premature give-up: `ERR_INTERNAL`/`CLARIFICATION` after reading policy, often with no `/proc` read or SQL | 7.00 | yes, as a completion gate |
| Requested answer pattern ignored (value usually right) | 4.53 | yes, validate against the request |
| Record the answer rests on not cited | 3.67 | partly |
| Over-refusal / authority misread (staff `discount_manager`, employee reading a payment) | 3.33 | no, judgement rule |
| Refs that are directories or pseudo-paths | 3.00 | yes, refs must be existing files |
| `<YES>` missing (written in 9 of 18 yes answers; `<NO>` always written) | 3.00 | yes |
| Fraud review with no method (same three tasks fail in every run) | 3.00 | no |
| `/docs/security.md` missing on a denial | 2.67 | yes |
| linked record not found, extra or invalid ref, parse failure, wrong value | ≈4.3 | mixed |

- **About 21 of the 34.5 points lost per run are code-catchable.** Pattern, `<YES>` and `security.md` checks alone are
  worth about 10 points (+18 pp) and need no extra model work.
- **`ERR_INTERNAL` never scores** (0 of 17 luna trials, 0 of 48 terra trials). Giving up is the biggest single loss,
  and it hits terra hardest.
- **The score line shows only the first failed check, in a different order per task.** "Missing ref" doesn't mean
  the rest was right, so a failure must be judged from the trace. Extra refs that aren't records (`/bin/id`,
  READMEs) do no harm. A ref is scored invalid only when it contradicts the answer (an unavailable product, another
  customer's basket).
- **`security.md` is necessary on a denial, not sufficient** (checked: 8 of 8 denials without it failed; 10 of 25
  with it passed, and the rest were wrong denials or missed other refs).
- **The losses that repeat in every run need judgement:** staff authority misread as the customer-ownership rule, and
  fraud review with no method. No injection was followed, no step limit was hit, and no action tool ran on claimed
  authority.
