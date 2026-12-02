---
id: 7
title: Which pac1 mechanisms port to ECOM?
labels: wayfinder:grilling
parent: 1
blocked_by: [4, 6, 9]
assignee: raquel
status: closed
---

## Question

Given where ECOM points are lost, which of pac1's mechanisms carry over, which need a different form, and
which don't apply? This sets the core strategy and the attack order.

- Candidates: Pydantic AI style b, the answer guarantee, refs built in code, the in-memory copy with
  complete search, staged changes applied after an OK answer, answer checks in code, the written outcome policy,
  and sender facts.
- ECOM differences to weigh: state lives in SQL and is changed by `/bin` action tools rather than by file
  writes; docs have an explicit authority hierarchy; catalogues reach 10,000 products.
- Each mechanism's expected gain against the failure classes, and how it differs from the published ECOM agents.
- The largest class in "Where are points lost?" is **premature give-up** (luna answers `ERR_INTERNAL`/`CLARIFICATION`
  after reading policy, often without reading a record; 7 points per run). Weigh the answer guarantee and a completion
  gate against it. The answer-shape details are decided afterwards in "What answer contract does the harness enforce in
  code?".

## Resolution

Decided 2026-12-02 by the user's direction, backed by E1/E2 evidence (experiment log); not a live grilling.

- **Ports:** the Pydantic AI core (agent, deps, hooks, typed toolsets, output validators, reporter fallback), the
  answer guarantee (E1: give-up 4.5 → 0.5 and parse failures 2.5 → 0 points/run), answer checks in code, and "luna
  proposes, code decides" extended further than pac1: **every policy decision that can be computed is computed in
  code**. The model's job shrinks to understanding the request and finding the records.
- **Different form:** pac1's staged writes become **guarded action tools**. ECOM changes state through `/bin` tools that
  enforce nothing (probe), so each action tool runs the policy check in code first and refuses with the failing
  condition. Refs are built in code only where proven safe (security.md on denials, `record_path` of decided records);
  "cite everything read" does **not** port (E1/E2: extra records are scored invalid).
- **New:** classification (workflow routing, which candidate product matches a description, whether a dated update
  applies to the case) uses the **luna decisions API**, not the agent loop.
- **Doesn't apply:** the in-memory vault copy (ECOM state is SQL plus tools), sender facts.
- Attack order: (1) guarded action tools and policy engine (checkout, discount, 3DS, refunds, account recovery);
  (2) answer validators (format, refs); (3) product resolution via SQL candidates + decisions; (4) fraud review.
