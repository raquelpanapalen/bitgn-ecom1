---
id: 10
title: What answer contract does the harness enforce in code?
labels: wayfinder:grilling
parent: 1
blocked_by: [7]
assignee:
status: open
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
