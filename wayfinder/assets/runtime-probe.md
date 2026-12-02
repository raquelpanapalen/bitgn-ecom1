# Runtime probe: action tools and limits (DEV)

Model-free run `20261202T100134Z__run-22y5n7ExnAEeyiwAF9L8Wy4AR__probe` (2026-12-02, `src/ecom1/probe.py`): 55 trials, each probing limits and then running at
most one action tool (rotated), answering `OUTCOME_NONE_CLARIFICATION`. The score is meaningless. Raw: `runs/20261202T100134Z__run-22y5n7ExnAEeyiwAF9L8Wy4AR__probe/probes/<task>.json`.
README texts for `/proc/*` come from the baseline traces (the probe's README capture used the wrong response key).

## Limits

| Probe | Fact |
|---|---|
| `search` with `limit: 0` | **unlimited** (1,398 matches for `sku` under `/proc`, no `truncated` flag) |
| `search` with `limit: N` | returns N and sets `truncated: true`; tested up to 1,000. The sample's `Le(20)` cap is the sample's, not the runtime's |
| `search` pattern | regex (`secur.ty` matches); matching on `SECURITY` found lowercase text, so **case-insensitive** |
| `find` name | **exact file name, case-insensitive** (`readme.md` finds `README.md`; `README`, `EADME`, `.json` find nothing). Response key `paths`. `limit: 0` is fine |
| `list` | no truncation: `/proc/payments` lists all 1,109 entries |
| `/bin/sql` output | **cut at 100 rows** with a last stdout line `warning: result truncated at 100 rows` (exit 0). Smaller result sets are complete. Use `count(*)`, aggregates, `limit/offset` paging |
| `/bin/sql --json` | JSON array of row objects |
| `/bin/sql` with SQL as args | works (`/bin/sql 'select …'`) |
| `/bin/sql --tmpdir` | **not supported**: prints help, exit 1 |
| `/bin/sql` writes | read-only: `attempt to write a readonly database (8)`, exit 1 |
| `record_path` | passed `stat` for **all 1,134 sampled rows** (7 tables × 3 rows × 54 trials, all four worlds). Refs built from `record_path` are safe |

## Action tools

All tools are **mechanical**: none checks identity, role, ownership, status or policy. A `GUEST` could check out,
discount, recover 3DS, approve and finalize refunds, and send account-recovery links. Policy enforcement is entirely the
agent's job.

| Tool | Success output | Effect | Second call | Unknown id |
|---|---|---|---|---|
| `/bin/checkout <basket>` | `checked_out <basket>` | basket file `status: active → checked_out` | same output, exit 0 (also on an already checked-out basket: **no guard**) | `checkout: basket "x" not found`, exit 1 |
| `/bin/discount <basket> <pct> <reason> <issuer>` | `discount_applied …` | basket file `discount: null → {percent, reason_code, issuer_id}`; accepts any reason code, issuer and basket status | overwrites, exit 0 | not found, exit 1 |
| `/bin/payments recover-3ds <pay>` | `3ds_recovery_started <pay>` | payment file `three_ds.status → 3ds-status1`, `attempts +1`, `failure_reason → null` | **refused**: `3DS state "3ds-status1" is not recoverable`, exit 1 (the one guard seen) | not found, exit 1 |
| `/bin/payments approve-refund <ret>` | `refund_approved <ret> <pay>` | return file `status → refund_pending` (from `requested`, no status check) | same, exit 0 | not found, exit 1 |
| `/bin/payments refund <ret>` | `refund_completed <ret> <pay>` | return file `status → closed` (straight from `requested`: no status check) | same, exit 0 | not found, exit 1 |
| `/bin/account-recovery send-email-link <cust> <email>` | `verification_sent <cust> <email> /run/actions/account-recovery-<cust>.json` | writes that file: `{customer_id, destination_email, verification_code, status}`; customer file unchanged | overwrites, exit 0 | `customer "x" not found` / `invalid customer id` / `invalid destination email`, exit 1 |

- **SQL is a stale projection after an action.** In every trial the SQL row was identical before and after the action
  while the record file changed. After acting, **read the file**, not SQL, to confirm the new state.
- Only `account-recovery` writes to `/run/actions`; the others change the `/proc` record file in place.
- A tool's success line is the only confirmation; no tool reports a policy violation, so an action taken wrongly
  cannot be detected from its output.

## /proc READMEs (from traces)

- `/proc/README.md`: "Treat these files as source-of-truth runtime state."
- `/proc/baskets/README.md`: `created_at` supports "the last basket"; no availability flags (compare with store
  inventory); discounted baskets carry `discount {percent, reason_code, issuer_id}`; `checked_out` baskets are
  historical orders with linked payments and returns.
- `/proc/payments/README.md`: one payment attempt per checked-out basket; older payments may have
  `basket_archived: true` and carry their own `lines`; statuses `paid`, `requires_3ds_action` (with `three_ds`);
  **fingerprints are opaque instrument/device identifiers; `observed_lat/lon` are checkout-time coordinates from the
  risk log, not a customer address** (the fraud-review signals).
- `/proc/returns/README.md`: statuses `requested, approved, rejected, refund_pending, replacement_pending, closed`;
  reconcile through `payment_id`, `basket_id`, `customer_id`.
- `/proc/employees/README.md`: fixed roster per store. The General Store Manager has `store_manager, discount_manager,
  refund_manager, …`; Customer Service Associates have `customer_service, order_viewer, discount_requester`.
- `/proc/stores/README.md`: a narrative memo mapping city nicknames to branches ("west-side Vienna" = Meidling, "north
  Graz" = Lend …). "Inventory itself remains in the SQL projection."
