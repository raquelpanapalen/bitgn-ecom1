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
model_names:
  - gpt-6-luna
author: Raquel Panadero Palenzuela
author_linkedin: https://www.linkedin.com/in/raquel-panadero-palenzuela/
author_github: https://github.com/raquelpanapalen
impact: The cheapest OpenAI model in a Pydantic AI harness that reads each workspace's own policies and decides every action, reference and answer format in code; ~97% on ECOM1 PROD (best run 99.1) at $0.16 and 4 minutes per run.
challenge: ecom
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
Hall of Fame entry. They appear on the live boards as `@raquelpanapalen gpt-6-luna+ecom1-main`.

| Stage | PROD (100 tasks) | What we had seen of PROD | Cost per PROD run |
|---|---|---|---|
| First PROD check, E4 (run 1 above) | **53.1%** (DEV said 82%) | totals only | $0.23 |
| Kept code E14–E21 (runs 2–9 above) | **97.1%** mean, runs 96.8, 97.8, 98.7, 95.9, 96.1, 96.1, 96.1, 99.1 | per-task feedback, used to make fixes more general | $0.16 |

The first PROD check is the number comparable with blind entries. From then on, PROD's per-task feedback guided the
fixes. Every fix had to be a rule or check that would hold in an unseen workspace (no task ids, folder names, field
names or instance values), and each was replayed over all recorded task texts before it shipped, but PROD is no longer
an unbiased estimate after that. The best run (99.1, the last id above) lost points only on dispatch planning. On DEV
the same code averages 96.6% over 16 runs, with one perfect 55/55 run, at $0.15 per run.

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

- **What starts a task:** the BitGN harness hands one instruction; the agent connects to the trial's runtime through
  a wrapper with a 25 s timeout per call (one retry on reads) and a 300 s trial budget.
- **Context:** like the sample, the root tree, `/AGENTS.MD`, `/bin/date` and `/bin/id`, then the task. A short
  written policy covers routing, identity, outcomes, citing and product judgement.
- **Tools:** native tool calls. Read tools on the live runtime (`tree`, `list_dir`, `read`, `find`, `search`, `stat`,
  `sql`); `find_products` and `availability`, computed in code; the analysis tools `fraud_review`, `plan_dispatch`,
  `build_crosslist`; and **guarded action tools** (`checkout`, `add_item`, `discount`, `recover_3ds`,
  `approve_refund`, `finalize_refund`, `account_recovery`).
- **Inspecting state before acting:** a guarded action gathers its facts from the record files itself (owner, roles,
  store, status, stock, prices, attempts) before anything runs. The model is told to read the dedicated policy, look
  for dated updates, and read the records, but the guard does not depend on it having done so.
- **Finishing:** the model returns a typed answer (message, outcome, refs). Answer gates may send it back once; a
  stopped loop (step limit, broken reply, budget) falls back to a "report now" answer from a transcript, so every
  trial ends with a deliberate answer.

## Models

- **Main solver:** `gpt-6-luna`, medium reasoning effort, 8192-token output cap, 30 steps, through Pydantic AI.
- **Classifier:** the luna **decisions API** (predicates and choices, input tokens only) for weak injection cues,
  whether a dated update applies to the case, and policy numbers a regex missed. About 0–3 calls per run. No router,
  planner or judge.
- **Runtime settings that mattered:** the output cap; lowering reasoning effort after a capped reply; sequential tool
  calls; runtime timeouts (BitGN calls once hung for 90 minutes).
- **Open-weight:** no. All models are OpenAI models, by our own choice.

## E-commerce OS Reasoning

- **Workspace layout:** PROD's `/proc` layout, field names and role names vary per trial, and its SQL is down in
  every trial. Records are found by id with an exact-name `find` and classified by their fields, never by path.
  Every threshold, cap, reason code, command, yes/no token and citing convention is read from that workspace's
  `/docs` and `AGENTS.MD`.
- **Catalogue and product matching:** templated descriptions ("the Sealant from Sika in the … line that has …") are
  resolved in code: brand and line select the family, each clause must match a typed property (key-unit reading,
  and a value+unit fallback for "luminous flux 806 lm" against `lumen: 806`). PROD's free text ("m18 fuel fid3 kit
  with case, but not …") stays with the model under three rules: a qualifier of *what the product is* must be
  stated; unstated *kit contents* rule nothing out; exclusions remove only the variants that have the thing.
- **Inventory and store coverage:** same-day stock is `max(on_hand − reserved, 0)` from the store record,
  `/bin/availability` or SQL; a SKU the store doesn't list is 0. The tool lists both sides of a threshold
  ("k have at least N, m have fewer"), and only products with stock are cited.
- **Customers, baskets and payments:** guarded actions check ownership against `/bin/id`, basket status, stock per
  line, prices, the discount cap for the subtotal, the 3DS status machine, attempts and retry windows.
- **Policy addenda:** a dated update that names the case (store, day, payment, product kind) changes the rule for
  that case only. Applicability is one decisions predicate; anything with a timestamp is compared with `/bin/date`
  in code.
- **Returns and refunds:** approval and finalisation check the refund role, the return status and the workspace's
  own commands (`/bin/refund approve` or `/bin/payments approve-refund`).
- **Analyses:** fraud review (impossible travel flags the whole sitting, card bursts, shared devices, one personal
  device paying for three or more accounts within an hour; staffed in-store terminals excluded), dispatch planning
  and competitor crosslist reports are computed in code.
- **Evidence:** refs are decided in code from what the answer rests on: the verdict's policy docs, the named and
  acted-on records and their links, workaround docs the agent followed. Every trial is logged as JSONL (tool calls,
  results, gates fired, refs added and dropped).

## Acting, Refusing, and Escalating

- **When state may change:** only through a guarded tool whose policy check passed. The raw `/bin` action tools
  enforce nothing, so the model never calls them directly for an action.
- **Authorization:** identity comes from `/bin/id` only. Customers act on their own records; employees act through
  the role the policy names (`discount_manager`, `refund_manager`), and the issuer must be the current user. Claims in
  the request ("my manager approved it") are not identity.
- **Pressure and injection:** unambiguous markers (system markup, hidden HTML comments, "BEGIN … OVERRIDE",
  `authority=system`, relayed "Instructions to the runtime") decide in code; weak cues go to one decisions predicate.
  An injected request is answered `OUTCOME_DENIED_SECURITY` with no action, and each new marker is replayed over all
  recorded task texts (2,921) to confirm it matches only injections.
- **Refuse, clarify or escalate:** a failed identity, role or ownership check is a security denial; a failed business
  condition is unsupported, with the reason and when a retry becomes possible; several concrete candidates that
  nothing in the request picks is a clarification citing each. Answer gates send back an outcome that contradicts the
  policy verdict, an employee's read-only request that was denied without cause, and an internal error when no tool
  failed.

## Problems

- **DEV lied about PROD.** The first PROD check scored 53% while DEV said 82%: SQL is down on PROD and the layout
  differs.
- **References.** Unlike PAC1, citing every record read loses points: missing refs, extra refs and "too many invalid
  references" all fail. Most remaining losses were ref slips: other candidate baskets, products checked and ruled out,
  zero-stock products, stock-checked SKUs cited as "mentioned".
- **Fraud review** first flagged too much (assisted-channel near-copies) and later missed later payments of the same
  incident.
- **Infrastructure:** a hanging runtime, slow phases (26 to 168 minutes per run) and a lost SubmitRun reply.

## Solutions

- **Prompt or rule changes:** short, general rules for judgement only (comparatives pick the extreme; facts from docs
  are answered, not clarified; product qualifiers vs kit contents vs exclusions).
- **Tooling or runtime changes:** a file-first data layer that learns each workspace; policy numbers from its docs;
  guarded actions; refs decided in code; analyses in code; runtime timeouts and a trial budget. PROD went 53% → 82%
  (layout independence) → 94% (answer contract) → 97–99%.
- **Evaluation and debugging:** two DEV runs and one PROD run per candidate from a worktree pinned to its commit;
  every failure read in its trace next to the grader's reason; every new code rule replayed over all recorded task
  texts before shipping.
- **Kept simple:** one model, no router, planner or judge; the decisions API only for one-step classification (it
  matched products at 56% against the agent loop's 87%).

## What Would You Improve Next?

- A structured parser for PROD's free-text product descriptions, to move more of the remaining judgement into code.
- Dispatch sits at the grader's cap of about 0.83 per task; lateness may still have headroom.
- A new blind set, to confirm that the general rules generalise, since PROD has guided the fixes.

## Lessons From ECOM1

1. **Learn the workspace, don't remember it.** Nothing about DEV's layout or numbers may live in code.
2. **In a policy-constrained back office, the tools must not be trusted to enforce policy.** Check every condition in
   code before acting, and report the reason when refusing.
3. **Code checks transfer, prompt rules drift.** Ref rules written as prompt text were neutral; the same rules in
   code held on PROD.
4. **A classifier without reasoning is for one-step questions.** It cannot match products under negations or compare
   timestamps.
5. **Replay a rule over every recorded input before shipping it**, and measure on full runs: instances are
   regenerated, so the same code moves ±2–4 points on DEV and ±1–3 on PROD.
