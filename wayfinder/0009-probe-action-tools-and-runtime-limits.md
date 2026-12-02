---
id: 9
title: Probe the action tools and runtime limits
labels: wayfinder:task
parent: 1
blocked_by: []
assignee: raquel
status: open
---

## Question

What do the action tools and runtime calls actually do, so the harness can be designed against facts? A scripted,
model-free full DEV run (like `ecom1 snapshot`), probing only inside the trial's own throwaway workspace (AFK):

- Read `/proc/baskets/README.md`, `/proc/payments/README.md` and every other README (now always read by the snapshot).
- `find` and `search` with `limit: 0`: unlimited or not? How do find names match (substring, case)?
- `/bin/sql`: a large result (all `store_inventory` rows): cut off, and is it marked? `--json` shape. Does `--tmpdir`
  work with the query on stdin?
- `record_path` for catalogue, basket and payment rows in each world size: does it always pass `Stat`?
- Action tools on records the trial owns or can see: `checkout`, `discount`, `payments recover-3ds`,
  `approve-refund`, `refund`, `account-recovery`. Their success and failure output, and what changes afterwards
  (`/run/actions`, the record file, SQL). Run at most one action per trial and answer `OUTCOME_NONE_CLARIFICATION`;
  the score is meaningless.

Resolution records: per tool, its output, its effects and errors, plus the limit facts, in an asset.
