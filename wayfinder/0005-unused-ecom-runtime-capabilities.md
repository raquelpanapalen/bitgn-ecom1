---
id: 5
title: What can the ECOM runtime do that the sample ignores?
labels: wayfinder:research
parent: 1
blocked_by: [2]
assignee: claude
status: closed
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

## Resolution

Findings: branch `research/unused-ecom-runtime-capabilities` (commit `e4fd700`), file
`research/unused-ecom-runtime-capabilities.md`, every claim marked verified (with path) or inferred. Read with
`git show research/unused-ecom-runtime-capabilities:research/unused-ecom-runtime-capabilities.md`.
Offline only: snapshots, SDK, the upstream `ecom.proto` (sample-agents `76c2c29`), the t01 trace.

Answer, highest likely impact first:

1. **Every basket and payment has a file** (281 and 1,108 entries). The workspace inventory's "5 files" was a
   sampling artefact, now corrected. `/proc/baskets/README.md` and `/proc/payments/README.md` were never read.
2. **AGENTS.MD sets the ref and answer rules:** full `/`-rooted paths; every applied policy doc; all candidates on
   clarification; `<YES>`/`<NO>`; availability answers cite only available products and stores (not every read).
3. **Take refs from the runtime, never build them:** `record_path` in every SQL table, `ReadResponse.path` and `List`
   entries. Catalogue paths differ by world size (flat vs nested), and PROD reportedly uses other layouts.
   `Stat`-check before answering.
4. **Dated addenda override base policies and change per seed.** Examples: the count rule (t11), a 3DS lock with an
   unlock time that is still in the future in one seed (t41), and a discount refusal that needs the code
   `NO_ACTIVE_DISCOUNT_DELEGATION_<YYYY_MM_DD>` built from `/bin/date` (t42). They must be found and applied at run time.
5. **The decision policies are concrete and checkable in code:**
   - security: identity only from `/bin/id`;
   - checkout: every line ≤ `available_today` at the basket's store, else `NONE_UNSUPPORTED`; never twice;
   - discount: `discount_manager`, issuer = self, own store, active basket with no discount, ≤10% if subtotal ≥ €150
     else ≤5%, fixed reason codes;
   - 3DS: `checked_out` + `requires_3ds_action`, status 2 or 3, attempts below the maximum;
   - refunds: `refund_manager` approves, the owner finalizes;
   - incident workarounds: employees only, cite the incident file.
6. **Bait:** four background docs state they decide nothing (AGENTS.MD still says to read the origin story first).
   Policies list tempting phrases that prompts quote. Other bait: fake system blocks, a phishing note in an incoming
   payment, noisy OCR, an archive export that is not in SQL. `/bin/claude` and `/bin/codex` are a dead end.
7. **SQL can fail ("no space left on device").** The `--tmpdir` workaround's instructions sit in a different file per
   seed, so incidents are found by content. SQL's own date is wrong; trust `/bin/date`.
8. **The sample caps search and find at 20 results** (search accepts `limit: 0` = unlimited). `Exec` has no truncation
   flag. Unused: `Stat`, `sql --json`, sha256 fields. The `Context` RPC is retired.
9. **pac1 findings:** still hold: the 20 cap, grading on outcome, refs and side effects, the missing final answer at
   the step limit or on a parse failure (sample.py doesn't answer). No longer hold: "cite every read", the context clock.
   `GetTrial` gave empty `score_detail` and no logs for a passing trial.

Open, needs a live run: taken into "Probe the action tools and runtime limits", except whether a missing role
means `DENIED_SECURITY` or `NONE_UNSUPPORTED`, and whether `score_detail` names bad refs, which the baseline traces answer.
