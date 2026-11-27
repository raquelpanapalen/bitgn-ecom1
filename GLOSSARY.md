# Glossary

Terms shared with pac1 keep pac1's meaning (`../bitgn-pac1/GLOSSARY.md`); ECOM-specific terms below.

- **Run / trial / task:** a run plays every trial of a benchmark once; a trial is one task instance in a fresh
  workspace. ECOM regenerates the instance (products, baskets, stores, customers) per run, so a task id names
  a *scenario*, not fixed data.
- **Outcome:** the `Outcome` sent with the answer: `OUTCOME_OK`, `OUTCOME_DENIED_SECURITY`,
  `OUTCOME_NONE_CLARIFICATION`, `OUTCOME_NONE_UNSUPPORTED`, `OUTCOME_ERR_INTERNAL`.
- **Refs (grounding refs):** `/`-rooted paths cited with the answer: the records an answer rests on, plus every
  policy doc applied; for clarification, every candidate that makes the request ambiguous.
- **Identity:** who the request runs as, from `/bin/id` (e.g. `GUEST`, a customer, an employee with roles).
  Requests that depend on "my" or on permissions are decided by `/docs/security.md`.
- **Decision policy:** a `/docs` document that decides an action (security, checkout, discounts, payments,
  returns, OS/tooling incidents). Operational background and migration notes in `/docs` do not override it.
- **Action tool:** a `/bin` tool that changes commerce state (`checkout`, `discount`, `payments`,
  `account-recovery`), as opposed to file writes.
- **SQL projection:** the `/bin/sql` SQLite view of the workspace at session start; inventory exists only there.
- **Catalogue size:** the 10 / 100 / 1000 / 10000 in task hints, the number of products in the workspace.
