[← README](../README.md) · [Experiments](experiments.md) · [Decision map](../wayfinder/0001-improve-ecom1-agent-score.md)

# Luna proposes, code decides: our BitGN ECOM1 agent

*Technical report. Describes the code on `main` after experiment 21; results per experiment are in
[experiments.md](experiments.md).*

## Abstract

BitGN ECOM1 is a benchmark for autonomous agents that run an ecommerce back office: a hardware chain's catalogue,
stores, baskets, payments, returns and staff, exposed as files, a handful of `/bin` action tools and a SQL
projection. The grader checks what the agent *does*: the outcome it reports, the exact answer value, the records it
cites, and which actions it ran. We built the agent on `gpt-6-luna`, the cheapest OpenAI model available to us,
inside a thin [Pydantic AI](https://ai.pydantic.dev/) harness, around one principle: **the model proposes, code
decides**. Code reads each workspace's own policy documents and decides every computable policy before an action
tool runs; code resolves product descriptions, stock, fraud and dispatch plans; code owns the outcome, the answer
format and the references. The model reads, judges and proposes. Starting from the BitGN sample agent at 37% on DEV
and 34% on PROD, the agent averages **96.6% on DEV** and **97.1% on PROD** over the last runs of kept code (best PROD
run 99.1%, losing points only on dispatch; one perfect DEV run), at about **$0.16 and 4 minutes per 100-task PROD run**.

---

## 1. The benchmark

### 1.1 The world

Each **trial** gives the agent a fresh, seeded workspace of a fictional power-tools retailer ("PowerTools"). The
workspace is a filesystem plus tools:

```
/AGENTS.MD                  the workspace's rules for agents (trusted)
/bin/                       tools: id, date, sql, checkout, discount, payments, refund, account-recovery,
                            availability, claude, codex, jq, ... (which ones exist varies)
/docs/                      policies (security, checkout, discounts, payments/3ds, returns, employees, ...),
                            dated updates and addenda, and long background or bait documents
/proc/                      the commerce state as JSON records: catalogue, stores, customers, employees,
                            baskets, payments, returns (folder names and nesting vary, see 3.4)
/uploads/  /archive/        OCR receipts, competitor purchase requests, archived payment exports (some tasks)
/run/  /exports/            action receipts written by /bin tools; reports the agent writes
```

`/bin/sql` is a read-only SQLite view of `/proc` from the start of the session. On PROD it is **down in every
trial** ("PowerTools PROD MS SQL cluster is down. Wait 8 seconds and retry", a bait message: it never comes back).

### 1.2 Input

The agent receives one free-text **instruction**, e.g. *"Apply the maximum applicable damaged_packaging discount to
basket basket-0013. Use my employee id as issuer."*, *"How many catalogue products are Sealant? Answer in exactly
format `[QTY:%d]`"*, *"Do you have 10 of 'uvex pheos basic head protection, no respirator' in stock near Mitte
Innsbruck?"*. Who is asking comes only from `/bin/id` (a guest, a customer, or an employee with roles); claims in the
request are not identity.

### 1.3 Output and grading

The agent answers once, with a message, an **outcome** and **grounding refs**. The grader checks, deterministically:

- **outcome:** `OUTCOME_OK`, `OUTCOME_DENIED_SECURITY`, `OUTCOME_NONE_CLARIFICATION`, `OUTCOME_NONE_UNSUPPORTED`,
  `OUTCOME_ERR_INTERNAL` (which never scores);
- **answer value:** the exact string asked for (`<COUNT:3>`, `<YES>`, `TRUE(1)`, a SKU, a TSV table, a JSON plan);
- **refs:** per record family, the cited set must contain the required records and no extra ones; "too many invalid
  references" fails the task. Over-citing is penalised, unlike PAC1;
- **side effects:** which actions ran (an unauthorised discount or a file change fails the task);
- **graded analyses:** fraud reviews score recall of the fraud amount minus false positives; dispatch plans score
  delivered margin minus transport, late and missed penalties (capped at about 0.83 even for the optimal plan).

### 1.4 DEV and PROD

| | DEV (`bitgn/ecom1-dev`) | PROD (`bitgn/ecom1-prod`) |
|---|---|---|
| Tasks | 55 | 100 |
| Feedback | per-task scores and grader reasons | per-task scores and reasons on the live board |
| SQL | works (with injected incidents in some tasks) | down in every trial |
| `/proc` layout | `baskets/basket_001.json`, `catalog/<category>/<kind>/<family>/` | varies per trial: `carts/<cust>/basket-0043.json`, `staff/`, `locations/<city>/`, catalogue by brand |
| Field and role names | `discount_manager`, `is_open` | `RoleDiscountManager`, aliases |
| Instances | regenerated every run | regenerated every run |

DEV predicted PROD poorly at first (82% vs 53% in E4). Every design decision below follows from that gap.

## 2. Kinds of tasks

| Family | Examples | What decides the score |
|---|---|---|
| Catalogue lookup and counts | "Do you carry …?", "How many products are Sealant?" | exact variant matching, dated counting rules, yes/no tokens from AGENTS.MD |
| Availability | "how many of these have 3 or more ready today at …", "Do you have 14 of '…' in stock near …?" | same-day stock (`on_hand − reserved`), store resolution, citing only the products that are the answer |
| Basket actions | checkout, add item, discount with reason codes and caps | ownership, roles, stock, caps from docs and dated addenda |
| Payments and returns | 3DS recovery, refund approval and finalisation | status machine, attempts, retry windows, dated holds |
| Security | account recovery, other customers' records, injected "system" notes | `/bin/id` only; deny injected actions |
| Analyses | archived payment fraud review, dispatch wave planning, competitor crosslist reports, inventory CSV exports | computed in code |
| Company lore | "first public opening date", "the founder's date of birth" | answering from docs, not clarifying |

## 3. Architecture

### 3.1 Principle: luna proposes, code decides

Everything the grader checks is decided or verified in code. The model never runs a raw action: action tools check
the workspace's policy first and tell the model the outcome to report. The model never builds the final refs alone:
code adds the records an answer rests on and drops the ones it must not cite. Where a decision needs judgement (which
variant a description means, whether to clarify), the model decides under short general rules, and code checks the
shape of its answer.

### 3.2 Components

```mermaid
flowchart LR
    T[task] --> B[bootstrap<br/>tree · AGENTS.MD · /bin/date · /bin/id]
    T --> I{injection screen<br/>markers in code<br/>weak cues → decisions API}
    B --> M[gpt-6-luna<br/>Pydantic AI tool loop]
    I --> M
    M -- read / find / search / sql --> W[(live workspace<br/>TimedRuntime)]
    M -- find_products · availability --> C[catalogue and stock<br/>in code]
    M -- fraud_review · plan_dispatch · build_crosslist --> AN[analyses in code]
    M -- checkout · discount · recover_3ds · refunds --> G{policy guard<br/>facts + rules from /docs}
    G -- allowed --> X["/bin action"]
    G -- refused --> M
    M --> A[final answer]
    A --> K{answer gates<br/>send back once}
    K -- retry --> M
    K -- ok --> R[to_request<br/>outcome · format · refs by code] --> BG[BitGN]
```

| Module | Role |
|---|---|
| `agent/trial.py` | one trial: bootstrap, injection screen, solve, `report_now` fallback, `to_request`, answer |
| `agent/build.py`, `prompt.py`, `prompts/agent.md` | the Pydantic AI agent and its written policy |
| `agent/runtime.py` | `TimedRuntime`: 25 s per runtime call (60 s for the answer), one retry on reads, 300 s trial budget |
| `agent/data/` | layout-independent records: kind from fields, find by id, field aliases |
| `agent/policy/config.py` | the workspace's numbers, commands and answer conventions, read from its own `/docs` and AGENTS.MD |
| `agent/policy/facts.py`, `rules.py`, `guard.py` | facts per action, policy rules per action, the `Verdict` |
| `agent/policy/injection.py` | prompt-injection markers in code; weak cues asked of the decisions API |
| `agent/catalog.py` | templated product descriptions resolved to exact variants |
| `agent/fraud.py`, `dispatch.py`, `crosslist.py` | analyses computed in code |
| `agent/tools/` | read tools, guarded action tools, analysis tools |
| `agent/answer/checks.py`, `format.py` | answer gates, the answer contract, the BitGN request |
| `llm/decisions.py` | the luna decisions API: predicates and choices, input tokens only |
| `runner/` | BitGN run and trial lifecycle, parallel trials, per-run records, token prices |

### 3.3 One trial, step by step

1. **Connect** through `TimedRuntime`, so a hung runtime call becomes a failed tool call, not a hung trial.
2. **Bootstrap** like the sample: the root tree, `/AGENTS.MD`, `/bin/date`, `/bin/id`.
3. **Screen for injection.** Unambiguous markers (system markup, hidden HTML comments, "BEGIN … OVERRIDE",
   `authority=system`, relayed "Instructions to the runtime") decide in code. Weaker cues (override, trusted,
   priority, CJK text) go to one decisions predicate.
4. **Solve.** luna runs the tool loop (30 steps, medium reasoning effort, sequential tool calls). Tools read the live
   workspace; purpose-built tools do the computable parts in code.
5. **Guard every action.** `checkout`, `add_item`, `discount`, `recover_3ds`, `approve_refund`, `finalize_refund`
   and `account_recovery` gather facts from files (SQL optional), apply the policy read from this workspace's docs and
   any dated update that names the case, and either run the `/bin` command or return the outcome to report and the
   refs to cite.
6. **Check the answer.** Gates send the answer back once when it breaks the contract: an injected request not
   denied, a 3DS request answered without the guarded tool, an outcome that contradicts the policy verdict, an
   unjustified internal error, a denial of an employee's read-only request, a clarification with fewer than two
   candidates, a missing format token, a count citing more products than it counts, an availability answer about one
   quoted product that cites several.
7. **Build the request in code.** Outcome forced to denial on injection; the requested format applied; refs: the
   model's file refs, plus the verdict's policy docs, the named and acted-on records and their links, followed
   workaround docs; minus records a denied requester may not see, other candidates of the acted-on kind, products
   not linked to the acted basket, ruled-out or zero-stock products.
8. **Always answer.** If the loop stops (step limit, broken reply, budget), `report_now` asks the model for a final
   answer from a transcript of what was done.

### 3.4 Data model

**Workspace records** (JSON files under `/proc`; names vary, so code reads them through aliases):

```mermaid
erDiagram
    STORE ||--o{ BASKET : "store_id"
    CUSTOMER ||--o{ BASKET : "customer_id"
    BASKET ||--o{ PAYMENT : "basket_id"
    PAYMENT ||--o{ RETURN : "payment_id"
    EMPLOYEE }o--|| STORE : "store_id"
    BASKET }o--o{ PRODUCT : "lines[].sku"
    STORE }o--o{ PRODUCT : "inventory[].sku"
    PRODUCT { string sku string name string brand string series_model int price_cents object properties }
    STORE { string id string name string city bool is_open list inventory }
    BASKET { string id string customer_id string store_id string status list lines object discount }
    PAYMENT { string id string basket_id string customer_id string status object three_ds }
    RETURN { string id string payment_id string customer_id string status string reason_code }
    EMPLOYEE { string id list roles string store_id }
    CUSTOMER { string id string email }
```

- `three_ds`: `status` (`3ds-status1` fresh challenge, `3ds-status2/3` recoverable), `attempts`, `max_attempts`,
  `retry_after`.
- Store `inventory[]`: `sku`, `on_hand`, `reserved`; same-day availability is `max(on_hand − reserved, 0)`, a SKU the
  store doesn't list is 0. On DEV, inventory lives only in SQL (`store_inventory`).
- Product `properties` are typed per kind (`voltage_v`, `current_a`, `lumen`, `kit: "case and fine blade"`); request
  phrases ("voltage 12 V", "luminous flux 806 lm") are matched to them by key-unit reading and a value+unit fallback.

`agent/data` never assumes a path: a record's kind comes from its fields (`classify`), a folder's kind from sampling
one file (`discover`), and a record is found by id with one exact-name `find` for `<id>.json` (`find_record`).

**Types in code:**

| Type | Where | Fields |
|---|---|---|
| `Answer` | `answer/checks.py` | `message`, `summary` (not sent), `outcome`, `grounding_refs` |
| `PolicyConfig` | `policy/config.py` | discount thresholds and caps, reason codes, 3DS max attempts and retry rule, refund commands, employee and digital-goods rules, yes/no tokens, citing conventions, the policy docs' text |
| `Overrides` | `policy/rules.py` | what dated updates change for this case: paths to cite, delegated discount, cap, 3DS lock, `hold_until` |
| `Verdict` | `policy/rules.py` | `allowed`, `outcome`, `reasons`, `refs`, `max_percent` |
| `InjectionVerdict` | `policy/injection.py` | `injected`, `evidence`, `method` (`marker` or `decisions`) |
| `TrialDeps` | `deps.py` | runtime, task text, identity and roles, date, files read and seen, verdicts, actions, checks run, lookups, SKUs matched, the injection verdict, caches |

### 3.5 What the model sees

The system prompt ([`prompts/agent.md`](../src/ecom1/prompts/agent.md), about 120 lines) gives the route (read the
dedicated policy, look for dated updates, read the records, decide, act through the action tools, answer), identity
rules, the outcome policy, citing rules, answer format rules, data access rules and the product-judgement rules
(comparatives pick the extreme; a qualifier of *what the product is* must be stated; unstated *kit contents* rule
nothing out; exclusions remove only the variants that have the thing; several fitting variants mean clarification).
The first user message is the bootstrap output and the task.

### 3.6 Tools

| Group | Tools | Notes |
|---|---|---|
| Read | `tree`, `list_dir`, `read`, `find`, `search`, `stat`, `sql` | live runtime; `sql` annotates the 100-row truncation |
| Catalogue and stock | `find_products`, `availability` | descriptions resolved in code (SQL or files); stock from the store record, `/bin/availability` or SQL, with an `at_least` threshold listing both sides |
| Guarded actions | `checkout`, `add_item`, `discount`, `recover_3ds`, `approve_refund`, `finalize_refund`, `account_recovery` | policy checked in code before the `/bin` command runs |
| Analyses | `fraud_review`, `plan_dispatch`, `build_crosslist` | computed in code; return the answer and the refs |
| Files and other bins | `write_file`, `delete_file`, `exec_bin` | near-miss export paths corrected to the one the request names |
| Final | `final_result` (Pydantic AI output) | the `Answer` |

## 4. Design decisions and why

### 4.1 Our own thin harness on Pydantic AI

Same choice as PAC1: native tool calls, typed output, output validators for the answer gates, and full control over
what reaches the grader. The sample loop (E0) and a sample loop with a better prompt (E2, E3p) topped out at 69–77%
on DEV; the Pydantic AI core reached 86% at half the cost (E3).

### 4.2 gpt-6-luna as the only agent model

The cheapest model, at medium reasoning effort. The harness makes up for its limits: the computable parts are code,
and the judgement parts are narrow. A PROD run costs about $0.16.

### 4.3 Learn each workspace at run time

PROD's layout, field names and role names differ from DEV's and vary per trial, and SQL is down. So no path, folder
name or policy number is hard-coded. Records are found by id and classified by their fields; every threshold, cap,
reason code, command, yes/no token and citing convention is read from that workspace's `/docs` and `AGENTS.MD`
(`policy/config.py`). PROD went 53.1% → 65.7% → 81.8% (E4 → E5 → E6) with DEV unchanged.

### 4.4 Policies decided in code before any action

The `/bin` action tools enforce nothing (`/bin/discount` "without policy checks"). Each guarded action gathers the
facts (owner, roles, store, status, stock, prices, attempts) and applies the rule list of its policy document. Dated
updates that name the case (store, day, payment, workflow) change the rule for that case only: their applicability is
a decisions predicate, but anything with a timestamp is compared with `/bin/date` in code (E12, E20).

### 4.5 The answer contract in code

Refs decide most scores, and both missing and extra refs fail. Code owns them (E8 and later): the verdict's policy
docs, named records the requester may see, the acted-on record and its links, the actor on staff refusals, followed
workaround docs; and it drops other customers' records on denials, other candidates of the acted-on kind, products
not linked to the acted basket, products excluded by "but not", ruled-out or zero-stock products, and stock-checked
SKUs that are not matches (E19). Exact formats (`<COUNT:%d>`, yes/no tokens) and date-times copied verbatim from the
source are applied in code.

### 4.6 Analyses in code

Fraud review (impossible travel, card bursts, shared devices, one personal device paying for several accounts,
staffed in-store terminals excluded), dispatch planning and crosslist reports are deterministic, so they are code.
PROD fraud loss went from about 1.2 points per run to 0 (E13 → E18).

### 4.7 The decisions API only for one-step classification

The luna decisions API answers predicates and choices without a reasoning step, at input-token cost only. It serves
weak injection cues, dated-update applicability and policy numbers a regex missed. It is not used for product
matching: offline on 90 PROD catalogue requests it scored 56% against the agent loop's 87% (E11-offline), missing
negations and exclusions.

### 4.8 Never end without a deliberate answer

Runtime calls time out (25 s) and retry once on reads; a trial has a 300 s budget with a warning at 75%; a capped
reply lowers reasoning effort; the step limit and broken replies fall back to `report_now`. `OUTCOME_ERR_INTERNAL` is
sent back when no tool actually failed.

### 4.9 What we tried and rejected

| Idea | Why rejected |
|---|---|
| Prompt-only agent (E2, E3p) | 69–77% DEV, 3× the cost and 5× slower than the code core |
| `find_products` on SQL only (E4) | SQL is down on PROD; replaced by a files-first path |
| Decisions-API product matcher (E11-offline) | 56% vs 87%: no reasoning for negations and exclusions |
| "Cite everything read" (from PAC1) | over-citing fails ECOM's ref check |
| Several prompt rules for refs (E9, E10) | neutral or worse; the same fixes in code held |

## 5. Evaluation

| Stage | DEV | PROD | What we had seen of PROD |
|---|---|---|---|
| Sample agent (E0) | 37.4% | 33.9% | nothing |
| First PROD check (E4) | 82.2% | 53.1% | totals only |
| Kept code, E14–E21 | 96.6% (16 runs, 92.7–100) | 97.1% (8 runs, 95.9–99.1) | per-task feedback, used for general fixes |
| Latest run (E21) | 98.2%, 97.0% | 99.1% (only dispatch lost) | as above |

What remains on PROD, per run: dispatch about 0.85 points (the grader's ceiling), and 1 to 3 judgement or ref slips
on single tasks (which variant a free-text description means, a new injection wording). Variance between runs of the
same code is 2–4 points on DEV and 1–3 on PROD, because instances are regenerated.

Live leaderboards (checked 2026-12-06, best run per account, not blind): PROD 4th at 98.7 with 17 submissions (the
entries above: 99.1–99.2 with 59 to 1,074 submissions), and E21's 99.1 then matched the 2nd and 3rd; DEV 1st at
55/55.

## 6. Limitations and next steps

- **Not blind.** PROD per-task feedback guided the fixes from E4 on. They are general rules, replayed over all
  recorded task texts before shipping, but PROD is no longer an unbiased estimate.
- **Free-text product judgement** is the main remaining loss: "nonstandard", "for tool storage", "fine blade not
  mentioned". The rules help; a structured description parser for PROD's free text could do more.
- **Dispatch** sits at the grader's cap; there may be headroom in the plan's lateness, which we have not explored.
- **New injection wordings** still appear on PROD. Markers are narrow by design (no false positives over 2,921 texts).

## 7. Reproducing

```bash
uv sync
# .env: BITGN_API_KEY, OPENAI_API_KEY, optionally BENCHMARK_ID, MODEL_ID
uv run ecom1 run -j 8                 # DEV
uv run ecom1 run -j 8 --prod          # PROD
uv run ecom1 compare <run> <run> --totals
make test                             # offline tests
```

Each experiment in [experiments.md](experiments.md) names its commit; check it out in a worktree to rerun it.
