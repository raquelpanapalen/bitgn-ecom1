---
id: 2
title: Snapshot a DEV workspace
labels: wayfinder:task
parent: 1
blocked_by: []
assignee:
status: open
---

## Question

What does an ECOM1 workspace contain, in full, so that the runtime, policy and authority questions can be
studied offline? Do the groundwork (AFK, no model calls):

- A scripted, model-free pass over one full DEV run (all 55 trials) that saves to `runs/<run>/snapshots/<task>/`:
  `/AGENTS.MD`, every README, all of `/docs`, every `/bin/<tool> --help`, the `/run` tree, the SQL schema,
  row counts per table, a sample of `/proc` records per folder, `/uploads`, `/archive`, `/proc/incoming`, and `date`/`id`.
- Compare across tasks: what is shared by every workspace, what varies (identity, date, catalogue size, docs
  addenda, injected files), and which files appear only for some task groups.
- Each trial answers `OUTCOME_NONE_CLARIFICATION` so the run scores but changes nothing.
  The score is meaningless and not a baseline.
- Done when the snapshot exists and a short inventory of shared vs. varying content is written to `assets/`.

Resolution records: where the snapshot lives, the run id, and the shared/varying inventory.
