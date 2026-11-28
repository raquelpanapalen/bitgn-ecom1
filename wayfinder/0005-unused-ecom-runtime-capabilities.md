---
id: 5
title: What can the ECOM runtime do that the sample ignores?
labels: wayfinder:research
parent: 1
blocked_by: [2]
assignee: claude
status: open
---

## Question

Which parts of the ECOM runtime and harness does the sample not use or misuse, and which matter for scoring?

- The generated SDK (`bitgn.vm.ecom.ecom_pb2`/`.pyi`: e.g. the `context` RPC, `stat`, find/search limits
  where 0 might mean unlimited, `truncated` flags) against `src/ecom1/agent/sample.py` (search/find capped at 20).
- The `/bin` tools from the workspace snapshot: arguments, which change state, how they report errors,
  what lands in `/run/actions`.
- How grading works per the docs and the snapshot: refs format (full `/`-rooted paths), policy docs as refs,
  `<YES>`/`<NO>`, exact answer formats, side effects as actions vs file writes.
- What pac1's research found that still holds here (see `../bitgn-pac1/wayfinder/0003-unused-environment-capabilities.md`).
