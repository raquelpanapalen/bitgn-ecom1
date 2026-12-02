---
id: 9
title: Probe the action tools and runtime limits
labels: wayfinder:task
parent: 1
blocked_by: []
assignee: raquel
status: closed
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

## Resolution

Done 2026-12-02 with a model-free probe run (`src/ecom1/probe.py`, 55 DEV trials, no model spend). Facts in the
[runtime probe asset](assets/runtime-probe.md).

- **Action tools enforce nothing.** No identity, role, ownership or status check (refund closes a `requested` return
  directly; checkout re-runs on a checked-out basket). The one guard: `recover-3ds` refuses a payment already in
  `3ds-status1`. Policy gates must live in the agent.
- **SQL goes stale after an action** (the file changes, the SQL row doesn't), so confirm state from the record file.
- **`/bin/sql` cuts output at 100 rows** with a `warning: result truncated at 100 rows` line; `--tmpdir` is unsupported;
  the database is read-only.
- **`search` with `limit: 0` is unlimited**, and a limit sets `truncated: true`. `find` matches exact names,
  case-insensitive. `list` doesn't truncate.
- **`record_path` passes `stat` in all 1,134 sampled rows** across the four worlds: refs from `record_path` are safe.
