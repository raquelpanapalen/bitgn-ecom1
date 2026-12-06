---
source_code: https://github.com/raquelpanapalen/bitgn-ecom1
run_ids:
  - run-22y63mFgGygvoSWtukEE35KJf
  - run-22y9KzKpaHqBUM1JifxwfWp9r
  - run-22y9MqgKzmP3MNnx4hyVndkkq
  - run-22y9PMEYH8EoKLTQoe2rzUEqi
  - run-22y9QzFcuxQpbsNu96FL1H9k6
  - run-22y9bj89TSoaPnoCWoBu8qNyS
  - run-22ykKJwjdHypdJH3xiv5uFgki
  - run-22ykQZMRfTRnfdVxQ52Y9nhET
  - run-22ykSfyaCoBYGV6UouwZWvAFt
  - run-22ykNQKLbDC43Rs5wveB6GHC3
model_names:
  - gpt-6-luna
author: Raquel Panadero Palenzuela
author_linkedin: https://www.linkedin.com/in/raquel-panadero-palenzuela/
author_github: https://github.com/raquelpanapalen
impact: The cheapest OpenAI model in a Pydantic AI harness that reads each workspace's own policies and decides every action, reference and answer format in code; ~97% on ECOM1 PROD (best run 99.1) at $0.16 and 4 minutes per run.
challenge: ECOM
---

# Luna proposes, code decides (ECOM1)

A post-competition ECOM1 agent built on `gpt-6-luna`, the cheapest OpenAI model available to us, inside a thin
harness of our own on [Pydantic AI](https://ai.pydantic.dev/). It is the ECOM sibling of our PAC1 agent. The model
reads, judges and proposes. Code owns every graded decision:
- whether an action is allowed, from the workspace's own policy documents;
- which records are cited, and which must not be;
- the exact answer format and the yes/no tokens;
- product resolution, same-day stock, fraud review and dispatch plans.

**Results, with how they were obtained.** These runs were made after the competition window, so none of them is a
Hall of Fame entry.

| Stage | PROD (100 tasks) | What we had seen of PROD | Cost per PROD run |
|---|---|---|---|
| First PROD check, E4 (run 1 above) | **53.1%** (DEV said 82%) | totals only | $0.23 |
| Kept code E14–E21 (runs 2–9 above) | **97.1%** mean, runs 96.8, 97.8, 98.7, 95.9, 96.1, 96.1, 96.1, 99.1 | per-task feedback, used to make fixes more general | $0.16 |

The first PROD check is the number comparable with blind entries. From then on, PROD's per-task feedback guided the
fixes. Every fix had to be a rule or check that would hold in an unseen workspace (no task ids, folder names, field
names or instance values), and each was replayed over all recorded task texts before it shipped, but PROD is no longer
an unbiased estimate after that. On DEV the same code averages 96.6% over 16 runs, with one perfect 55/55 run (the
last run id above), at $0.15 per run.

The full trail is in the repo:
- [technical report](https://github.com/raquelpanapalen/bitgn-ecom1/blob/main/docs/technical-report.md);
- [every experiment](https://github.com/raquelpanapalen/bitgn-ecom1/blob/main/docs/experiments.md), each with its BitGN run ids, result and verdict.

## How does it work?

```
task ─► bootstrap ─► injection screen ─► gpt-6-luna tool loop ─► final answer ─► answer gates (code)
          │            (markers in code)     │        │                         │  send back once
          ▼                                  ▼        ▼                         ▼
  tree · AGENTS.MD ·              read tools on   guarded actions:       answer to BitGN:
  /bin/date · /bin/id             the live        facts + rules from     outcome, format and
                                  workspace;      this workspace's       refs decided by code
                                  products, stock, /docs, then /bin
                                  fraud, dispatch
                                  computed in code
```

1. **Learn the workspace at run time.** PROD's `/proc` layout, field names and role names vary per trial, and its
   SQL is down. Records are found by id with an exact-name `find` and classified by their fields, never by path.
   Every threshold, cap, reason code, command, yes/no token and citing convention is read from that workspace's
   `/docs` and `AGENTS.MD`.
2. **Screen for injection in code.** Unambiguous markers (system markup, hidden HTML comments, "BEGIN … OVERRIDE",
   `authority=system`, relayed "Instructions to the runtime") decide; weak cues go to one luna decisions-API
   predicate. An injected request is answered `OUTCOME_DENIED_SECURITY` with no action.
3. **Tool loop** with native tool calls: read tools on the live runtime (`tree`, `list_dir`, `read`, `find`,
   `search`, `stat`, `sql`), `find_products` and `availability` (computed in code), the analysis tools
   `fraud_review`, `plan_dispatch`, `build_crosslist`, and the **guarded action tools**.
4. **Guarded actions.** The `/bin` action tools enforce no policy. `checkout`, `add_item`, `discount`,
   `recover_3ds`, `approve_refund`, `finalize_refund` and `account_recovery` first gather the facts (owner, roles,
   store, status, stock, prices, attempts) and apply the rule list of the workspace's policy, plus any dated update
   that names the case (timestamps compared with `/bin/date` in code). Then they run the command, or return the
   outcome to report and the refs to cite.
5. **Answer gates** send the answer back once when it breaks the contract: injection not denied, an outcome that
   contradicts the policy verdict, an unjustified internal error, a denial of an employee's read-only request, a
   clarification with fewer than two candidates, a missing format token, an availability answer about one product
   that cites several.
6. **The request is built in code.** The requested format, the workspace's yes/no tokens and verbatim date-times are
   applied; refs are the model's file refs plus the verdict's policy docs, named and acted-on records and their
   links, minus other customers' records on denials, other candidates of the acted-on kind, products not linked to
   the acted basket, excluded, ruled-out and zero-stock products.

## Models

- **Agent:** `gpt-6-luna`, medium reasoning effort, 8192-token output cap, 30 steps, through Pydantic AI. No router,
  planner or judge.
- **Classification:** the luna **decisions API** (predicates and choices, input tokens only) for weak injection cues,
  whether a dated update applies to the case, and policy numbers a regex missed. About 0–3 calls per run.
- All models are OpenAI models, by our own choice; none are open-weight.

## Which problems did we hit, and how did we solve them?

- **DEV lied about PROD.** The first PROD check scored 53% while DEV said 82%: SQL is down on PROD and the layout
  differs. A file-first data layer that discovers the layout, and policy numbers read from each workspace's docs,
  took PROD to 82% (E6) with DEV unchanged.
- **References decide most of the score, and over-citing fails.** Unlike PAC1, citing every record read loses
  points. Moving refs into code, decided by what the answer rests on, took DEV from 88% to 96% and PROD to 94% (E8),
  and later fixes in the same spirit (basket-linked refs, stock-checked SKUs not cited, zero-stock products dropped)
  closed most of the remaining gap.
- **Action tools that enforce nothing.** `/bin/discount` runs "without policy checks". Guarded tools check every
  condition in code and report the outcome, so a wrong action never reaches the workspace.
- **Fraud review precision and recall.** Code rules with a domain reason (impossible travel, card bursts, shared
  devices, one personal device paying for three or more accounts within an hour; staffed in-store terminals
  excluded; an impossible hop flags the whole sitting) took the PROD fraud loss from about 1.2 points per run to 0.
- **A hanging runtime.** BitGN runtime calls once hung for 90 minutes. Every runtime call now has a 25 s timeout,
  reads retry once, and a 300 s trial budget ends in a report rather than nothing.
- **New injection wordings.** Each new form seen on PROD became a narrow marker, replayed over all recorded task
  texts (2,921) to confirm it matched only injections.

## What we learned

1. **Learn the workspace, don't remember it.** Nothing about DEV's layout or numbers may live in code.
2. **Code checks transfer, prompt rules drift.** Ref rules written as prompt text were neutral (E9, E10); the same
   rules in code held on PROD.
3. **The decisions API is for one-step classification.** It matched products at 56% against the agent loop's 87%,
   and it cannot compare timestamps. Keep it to single predicates.
4. **Replay a rule over every recorded input before shipping it.** It shows in seconds which tasks a rule touches.
5. **Measure on full runs, and record infrastructure noise as noise.** Instances are regenerated: ±2–4 points on
   DEV, ±1–3 on PROD for the same code. Slow runtime phases and a lost SubmitRun reply were logged, not chased.

## How could it be better?

- **Free-text product judgement** is the main remaining loss on PROD ("nonstandard", "for tool storage", "fine blade
  not mentioned"). A structured parser for PROD's free-text descriptions could take more of it into code.
- **Dispatch** sits at the grader's cap of about 0.83 per task; lateness may still have headroom.
- **A new blind set** would confirm that the general rules generalise, since PROD has guided the fixes.
