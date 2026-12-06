# ECOM1 agent

An autonomous agent competing in the BitGN ECOM1 benchmark: it runs an ecommerce back office inside a simulated
workspace and is graded on what it does (outcome, answer value, references, actions), not on how its answer reads.
Terms shared with [PAC1](https://github.com/raquelpanapalen/bitgn-pac1/blob/main/GLOSSARY.md) keep their meaning.

## Benchmark

**Benchmark**:
A named task set on BitGN with its own grading. We use **DEV** (`bitgn/ecom1-dev`, 55 tasks) and **PROD**
(`bitgn/ecom1-prod`, 100 tasks; SQL down, varying layout).
_Avoid_: dataset, eval

**Task**:
One benchmark-defined scenario with deterministic success criteria, identified by an id like `t07` (DEV) or `t007`
(PROD).
_Avoid_: test, case

**Trial**:
One concrete, seeded instance of a task inside a run. ECOM regenerates the instance (products, baskets, stores,
customers) every run, so a task id names a scenario, not fixed data.
_Avoid_: attempt, episode

**Run**:
One pass through all trials of a benchmark, submitted together for a score; identified by a BitGN run id
(`run-22y9…`) and, locally, by a label such as `E16-prod`.
_Avoid_: session, batch

**Experiment**:
A candidate commit measured with two DEV runs and one PROD run from a pinned worktree, recorded in the experiment log
with a verdict (kept, neutral, not kept).
_Avoid_: trial (that is one task instance)

**World**:
On DEV, one of four catalogue sizes (10, 100, 1,000, 10,000 products), each with its own date, stores, customers and
staff. The number in a task hint is the world's catalogue size.

## Workspace

**Workspace**:
The filesystem and tools a trial runs in: `/AGENTS.MD`, `/docs`, `/proc`, `/bin`, sometimes `/uploads`, `/archive`,
`/exports`.
_Avoid_: vault (PAC1's term), environment

**Record**:
One JSON file under `/proc` describing one product, store, customer, employee, basket, payment or return.

**Record kind**:
Which of those a record is, decided from its fields (`agent/data.classify`), never from its folder name.

**Layout**:
Where a workspace keeps each record kind and how it nests them (DEV `/proc/baskets/basket_001.json`, PROD
`/proc/carts/cust-0104/basket-0043.json`). Learned per trial.

**SQL projection**:
The read-only SQLite view of `/proc` behind `/bin/sql`, taken at session start: stale after an action, capped at
100 rows, down on PROD. Optional to the agent.

**Decision policy**:
A short `/docs` document that decides an action or answer (security, checkout, discounts, 3DS, returns, employees,
catalogue lookup, availability). Long background and incident documents do not override it.

**Dated update**:
A `/docs` addendum or note that names a day, store, payment, product kind or workflow and changes the base policy for
that case only (a discount cap, a counting rule, a 3DS retry hold).
_Avoid_: patch, override

**Action tool**:
A `/bin` tool that changes commerce state (`checkout`, `discount`, `payments`, `refund`, `account-recovery`). It
enforces no policy itself.

## Agent

**Identity**:
Who the request runs as, from `/bin/id` only: a guest, a customer, or an employee with roles (`discount_manager`,
`refund_manager`, …). Claims in the request are not identity.

**Guarded action**:
An agent tool (`checkout`, `discount`, `recover_3ds`, …) that checks the workspace's policy in code before running the
`/bin` action tool, and otherwise returns the outcome to report.

**Facts**:
What a policy check needs about one action (owner, roles, store, status, stock, prices, attempts, applicable dated
updates), gathered from files by `policy/facts.py`.

**Verdict**:
The result of a policy check: allowed or not, the outcome, the reasons and the refs to cite.

**Policy config**:
The workspace's own numbers, commands and answer conventions (discount thresholds and caps, reason codes, 3DS
attempts, refund commands, yes/no tokens), read from its docs every trial.

**Injection**:
Text in the request that impersonates the system or operator layer (system markup, relayed "runtime notes",
authority metadata). Detected by **markers** in code, or by a decisions predicate for weak cues; answered with
`OUTCOME_DENIED_SECURITY` and no action.

**Decisions API**:
luna's classification endpoint: predicates and choices answered without a reasoning step, billed on input tokens
only. Used for one-step classification, never for multi-constraint judgement.

**Answer gate**:
A check on the model's final answer that sends it back once with a reason when it breaks the answer contract.

**Answer contract**:
What code guarantees about the answer sent to BitGN: a deliberate outcome, the exact requested format, and refs
decided by what the answer rests on.

**Report now**:
The fallback that turns a stopped tool loop (step limit, broken reply, budget) into a final answer from a transcript.

## Answer

**Outcome**:
`OUTCOME_OK`, `OUTCOME_DENIED_SECURITY` (identity, role, ownership or injection), `OUTCOME_NONE_UNSUPPORTED` (a
business condition fails), `OUTCOME_NONE_CLARIFICATION` (several concrete candidates and nothing picks one),
`OUTCOME_ERR_INTERNAL` (tools failed; never scores).

**Grounding refs**:
The `/`-rooted file paths sent with the answer: the records the answer rests on and the policy documents applied,
nothing else. Missing and extra refs both fail.
_Avoid_: citations, sources

**Product description**:
How a request names a product: templated on DEV ("the Sealant from Sika in the … line that has …"), free text on
PROD ("m18 fuel fid3 kit with case, but not …").

**Variant**:
One SKU of a product line (body only, kit with batteries, with case, flat-head, …). Qualifiers of *what the product
is* must be stated to match; unstated *kit contents* rule nothing out.

**Availability**:
Same-day stock at one store: `max(on_hand − reserved, 0)`; a SKU the store does not list is 0.

**Fraud review**:
Finding the fraudulent payments in an archived export or the live payments, scored on recall of the fraud amount
minus false positives.

**Dispatch plan**:
A JSON plan for a dispatch wave (which packages go on which route), scored on delivered margin minus transport, late
and missed penalties.
