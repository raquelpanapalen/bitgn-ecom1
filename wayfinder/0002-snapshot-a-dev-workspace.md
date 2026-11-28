---
id: 2
title: Snapshot a DEV workspace
labels: wayfinder:task
parent: 1
blocked_by: []
assignee: claude
status: closed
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

## Resolution

Done (`uv run ecom1 snapshot`, `src/ecom1/snapshot.py`). Two model-free full DEV runs, no model spend:
`run-22xSfRvNwuWpWHhvxhCbvYkTP` (every file, the full catalogue included) and `run-22xSsy4NFEPgukKauRKMLNVP5`
(per task manifest with tool `--help`, `date`, `id`, SQL schema and row counts). Both are under `runs/`. The inventory
of shared and varying content is in [workspace inventory](assets/workspace-inventory.md).

Facts for later tickets:

- **The docs, READMEs and AGENTS.MD are identical in all 55 tasks.** Only dated addenda, uploads, archives, incoming
  payments and incident files vary, and only in the tasks that need them.
- **Four worlds:** catalogue size (10 / 100 / 1k / 10k) is paired with a fixed date; identity (`/bin/id`) is guest,
  customer, or employee with a role set, per task.
- **Every SQL basket and payment row has a file in `/proc`** (281 and 1,108 entries); inventory is SQL only.
  *Corrected 2026-11-28 by "What can the ECOM runtime do that the sample ignores?": this first said 5 files each,
  an artefact of the snapshot's sampling.*
- **Action tools are mechanical and enforce no policy** (stated in `/bin/README.md` and their `--help`).
  `/bin/claude` and `/bin/codex` refuse ("account not authorized").
- **SQL's clock is broken; trust `/bin/date`.** One t49 instance had `/bin/sql` fail with "no space left on device",
  so runtime incidents are real and regenerated per run.
- The ECOM client has no `context` RPC. A full read of a 10k workspace takes about 10 minutes serially, so a
  pac1-style in-memory copy of the whole catalogue is too slow; SQL or lazy reads are needed.
