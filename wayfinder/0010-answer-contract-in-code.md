---
id: 10
title: What answer contract does the harness enforce in code?
labels: wayfinder:grilling
parent: 1
blocked_by: [7]
assignee:
status: closed
---

## Question

Which parts of the final answer are built or checked in code, and which are left to the model? "Where are points lost?"
found about 10 points per DEV run lost to answer shape alone, mostly with the right value:

- **Requested answer pattern:** the instruction names a pattern (`<YES>`/`<NO>`, `<COUNT: n>`, amounts). Validate
  and repair it in code, or have the model re-answer?
- **Refs:** must be existing record files, not directories or pseudo-paths. Build them from `record_path` and the
  paths the agent read, or check what the model proposes? Which records count as "what the answer rests on"?
  Extra non-record refs are harmless; contradicting records are scored invalid.
- **Applied policy doc:** `/docs/security.md` on every `DENIED_SECURITY` answer, and the decision policy of the
  workflow in general.
- **Outcome:** `ERR_INTERNAL` never scored on DEV. Should code block it, or route it through a completion gate (see
  "Which pac1 mechanisms port to ECOM?")?

All checks must be general rules, never keyed to a DEV task or its instance values.

## Resolution

Decided by the agent on 2026-12-02 from experiment evidence (E3–E8 in the [experiment log](assets/experiment-log.md)).
The user delegated experiment decisions, so this grilling was not held live.

**Code owns the contract; the model proposes content.** Everything checkable is checked or built in code, from the
workspace's own docs, never from DEV values:

- **Answer pattern:** yes/no tokens come from the workspace's AGENTS.MD (`config.yes_token`/`no_token`, exact mode);
  requested patterns (`<COUNT:n>` etc.) are validated by an output gate that sends the model back once; times and
  amounts from a verdict are kept verbatim.
- **Outcome:** policy actions go through guarded tools whose verdict (`rules.decide`) fixes the outcome; prompt
  injection is decided before the model acts (`policy.injection`, decisions API only for unclear cues); `ERR_INTERNAL`
  is never an answer, and timeouts/budget end in `report_now` with the best answer so far.
- **Refs:** existence is checked; code adds what the answer rests on (the acted-on record, basket line products, the
  actor's staff record on staff refusals, named stores, records a verdict used, applied policy docs including
  `/docs/security.md` on security denials) and drops what it does not (near-miss products on a negative answer,
  every counted product on a count report unless asked or the workspace says to quote matches).
- **Evidence:** E3 (gates and guards) +18.6 pp DEV over the prompt-only loop; E6–E8 ref and convention rules took PROD
  65.7 → 94.1 and DEV to 96.0, at $0.15 per PROD run.
