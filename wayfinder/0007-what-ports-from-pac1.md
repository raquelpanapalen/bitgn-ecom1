---
id: 7
title: Which pac1 mechanisms port to ECOM?
labels: wayfinder:grilling
parent: 1
blocked_by: [4, 6, 9]
assignee:
status: open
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
