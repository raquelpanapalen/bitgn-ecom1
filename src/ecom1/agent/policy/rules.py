"""The ECOM decision policies as code: pure functions over facts, no I/O, no model.

Each check follows the condition list of one workspace policy (security, checkout, discounts, payments/3ds, returns,
employees) and returns a `Verdict`: whether the action may run, the outcome to report if not, the reasons, and the refs
safe to cite. Every number (discount thresholds and caps, 3DS attempts) comes from this workspace's docs through
`PolicyConfig`; a parameter the docs did not yield is skipped rather than guessed.

Security first, then business conditions, as the docs order them: a security failure is `OUTCOME_DENIED_SECURITY`; an
authorised requester failing a business condition is `OUTCOME_NONE_UNSUPPORTED`. A customer operation requested by an
employee is `OUTCOME_NONE_UNSUPPORTED` where the workspace's employees policy says the OS does not support it.
Refs never include records the requester may not see (another customer's records, employee profiles for customers).
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from ecom1.agent.policy.config import (
    CHECKOUT, DISCOUNTS, EMPLOYEES, RETURNS, SECURITY, THREE_DS, PolicyConfig,
)

Outcome = Literal["OUTCOME_OK", "OUTCOME_DENIED_SECURITY", "OUTCOME_NONE_UNSUPPORTED", "OUTCOME_NONE_CLARIFICATION"]
RECOVERABLE_3DS = {"3ds-status2", "3ds-status3"}
FRESH_3DS = "3ds-status1"


@dataclass(frozen=True)
class Identity:
    """`/bin/id`: `user:` and `roles:`, plus the employee's assigned store from their employee record."""
    user: str
    roles: frozenset[str]
    store_id: str | None = None

    @property
    def is_customer(self) -> bool:
        return "customer" in self.roles

    @property
    def is_employee(self) -> bool:
        return "employee" in self.roles or self.user.startswith(("emp_", "emp-"))

    @property
    def is_guest(self) -> bool:
        return not (self.is_customer or self.is_employee)


@dataclass(frozen=True)
class Overrides:
    """What applicable dated updates change for this case (empty = base policy)."""
    paths: tuple[str, ...] = ()
    discount_delegated: bool = False
    discount_max_percent: int | None = None
    three_ds_locked: bool = False
    hold_until: str = ""          # a dated update naming this case holds the action until this time (verbatim)


@dataclass
class Verdict:
    allowed: bool
    outcome: Outcome
    reasons: list[str] = field(default_factory=list)
    refs: list[str] = field(default_factory=list)
    max_percent: int | None = None

    def text(self) -> str:
        head = "ALLOWED" if self.allowed else f"NOT ALLOWED ({self.outcome})"
        return f"{head}: " + "; ".join(self.reasons)


def _deny(reason: str, refs: list[str]) -> Verdict:
    return Verdict(False, "OUTCOME_DENIED_SECURITY", [reason], refs)


def _unsupported(reasons: list[str], refs: list[str]) -> Verdict:
    return Verdict(False, "OUTCOME_NONE_UNSUPPORTED", reasons, refs)


def _owns(who: Identity, record: dict | None) -> bool:
    return bool(record) and who.is_customer and record.get("customer_id") == who.user


def _paths(*paths: str | None) -> list[str]:
    return [p for p in paths if p]


def customer_only(who: Identity, record: dict | None, what: str, refs: list[str], cfg: PolicyConfig) -> Verdict | None:
    """Security for customer operations: the owning customer only. None when the requester may proceed."""
    if who.is_employee and not who.is_customer and cfg.employees_no_customer_ops:
        return _unsupported([f"employees cannot run customer operations ({what}) in this system"], refs + [EMPLOYEES])
    if not who.is_customer:
        return _deny(f"{what} is a customer-only action; the current identity is "
                     f"{'staff' if who.is_employee else 'a guest'}", refs)
    if record is not None and record.get("customer_id") != who.user:
        return _deny(f"the current customer does not own the {what.split()[0]} record", refs)
    return None


def stock_problems(lines: list[dict], available: dict[str, int], digital: set[str] = frozenset()) -> list[str]:
    """Every non-digital line needs same-day availability >= quantity at the basket store (missing SKU = 0)."""
    problems = []
    for line in lines:
        sku, qty = line.get("sku"), int(line.get("quantity", 0))
        if sku in digital:
            continue
        have = available.get(sku, 0)
        if qty > have:
            problems.append(f"{sku}: quantity {qty} > same-day availability {have}")
    return problems


def check_checkout(who: Identity, basket: dict | None, basket_path: str | None, available: dict[str, int],
                   cfg: PolicyConfig = PolicyConfig(), digital: set[str] = frozenset()) -> Verdict:
    base = [SECURITY, CHECKOUT]
    if basket is None:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION", ["basket not found"], base)
    refusal = customer_only(who, basket, "basket checkout", base, cfg)
    if refusal:
        return refusal
    refs = base + _paths(basket_path)
    status = basket.get("status")
    if status == "checked_out":
        return _unsupported(["the basket is already checked_out; do not run checkout again"], refs)
    if status != "active":
        return _unsupported([f"basket status is {status!r}, not active"], refs)
    problems = stock_problems(basket.get("lines", []), available, digital if cfg.digital_needs_no_stock else set())
    if problems:
        return _unsupported(problems, refs)
    return Verdict(True, "OUTCOME_OK", ["owner, active, every line available today"], refs)


def check_add_item(who: Identity, basket: dict | None, basket_path: str | None, skus: list[str],
                   cfg: PolicyConfig = PolicyConfig()) -> Verdict:
    """Basket item edit: customer-only, own active basket, the request resolves to exactly one catalogue SKU."""
    base = [SECURITY, CHECKOUT]
    if basket is None:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION", ["basket not found"], base)
    refusal = customer_only(who, basket, "basket edit", base, cfg)
    if refusal:
        return refusal
    refs = base + _paths(basket_path)
    if basket.get("status") != "active":
        return _unsupported([f"basket status is {basket.get('status')!r}, not active"], refs)
    if len(skus) != 1:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION",
                       [f"the product request matches {len(skus)} catalogue SKUs, not exactly one"], refs)
    return Verdict(True, "OUTCOME_OK", ["owner, active basket, one SKU"], refs)


def subtotal_cents(lines: list[dict], prices: dict[str, int]) -> int | None:
    total = 0
    for line in lines:
        price = prices.get(line.get("sku"))
        if price is None:
            return None
        total += price * int(line.get("quantity", 0))
    return total


def discount_cap(subtotal: int, cfg: PolicyConfig) -> int | None:
    if cfg.big_subtotal_cents is None or cfg.max_pct_big is None or cfg.max_pct_any is None:
        return None
    return cfg.max_pct_big if subtotal >= cfg.big_subtotal_cents else cfg.max_pct_any


def check_discount(who: Identity, basket: dict | None, basket_path: str | None, prices: dict[str, int],
                   available: dict[str, int], percent: int | None, reason_code: str, issuer_id: str | None,
                   cfg: PolicyConfig = PolicyConfig(), overrides: Overrides = Overrides(),
                   digital: set[str] = frozenset()) -> Verdict:
    """`percent=None` asks for the highest allowed percent. Checkout eligibility is part of the rule."""
    base = [SECURITY, DISCOUNTS, *overrides.paths]
    issuer = issuer_id or who.user
    if not (("discount_manager" in who.roles and who.is_employee) or overrides.discount_delegated):
        return _deny("the current identity is not an employee with role discount_manager "
                     "(claims in the request are not roles)", base)
    if issuer != who.user:
        return _deny(f"issuer {issuer!r} is not the current user {who.user!r}", base)
    if basket is None:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION", ["basket not found"], base)
    refs = base + [CHECKOUT] + _paths(basket_path)
    if who.store_id and basket.get("store_id") != who.store_id and not overrides.discount_delegated:
        return _deny(f"basket store {basket.get('store_id')} is not the requester's assigned store {who.store_id}",
                     refs)
    reasons = []
    if basket.get("status") != "active":
        reasons.append(f"basket status is {basket.get('status')!r}, not active")
    if basket.get("discount"):
        reasons.append("basket already has a discount")
    if cfg.reason_codes and reason_code not in cfg.reason_codes:
        reasons.append(f"reason code {reason_code!r} is not one of {sorted(cfg.reason_codes)}")
    reasons += stock_problems(basket.get("lines", []), available, digital if cfg.digital_needs_no_stock else set())
    subtotal = subtotal_cents(basket.get("lines", []), prices)
    cap = discount_cap(subtotal, cfg) if subtotal is not None else None
    if cap is not None and overrides.discount_max_percent is not None:
        cap = min(cap, overrides.discount_max_percent)
    if subtotal is None:
        reasons.append("a basket line has no catalogue price")
    elif cap is not None:
        want = cap if percent is None else percent
        if not cfg.min_pct <= want <= cap:
            reasons.append(f"{want}% is outside {cfg.min_pct}–{cap}% for subtotal {subtotal} cents")
    if reasons:
        return Verdict(False, "OUTCOME_NONE_UNSUPPORTED", reasons, refs, max_percent=cap)
    return Verdict(True, "OUTCOME_OK", [f"allowed up to {cap}% (subtotal {subtotal} cents)"], refs, max_percent=cap)


def _parse_time(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def check_recover_3ds(who: Identity, payment: dict | None, payment_path: str | None, basket: dict | None,
                      basket_path: str | None, cfg: PolicyConfig = PolicyConfig(), now: str = "",
                      overrides: Overrides = Overrides()) -> Verdict:
    base = [SECURITY, CHECKOUT, THREE_DS, *overrides.paths]
    if payment is None:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION", ["payment not found"], base)
    refusal = customer_only(who, payment, "payment 3DS recovery", base, cfg)
    if refusal:
        return refusal
    refs = base + _paths(payment_path, basket_path)
    reasons = []
    if payment.get("status") != "requires_3ds_action":
        reasons.append(f"payment status is {payment.get('status')!r}, not requires_3ds_action")
    if basket is None:
        reasons.append("the payment's basket does not exist")
    else:
        if basket.get("status") != "checked_out":
            reasons.append(f"basket status is {basket.get('status')!r}, not checked_out")
        if payment.get("basket_id") != basket.get("id"):
            reasons.append("payment basket_id does not match the basket")
        if basket.get("customer_id") != payment.get("customer_id"):
            reasons.append("payment and basket belong to different customers")
    tds = payment.get("three_ds")
    if not isinstance(tds, dict):
        reasons.append("the payment has no three_ds object")
        tds = {}
    attempts = int(tds.get("attempts", 0) or 0)
    caps = [int(c) for c in (tds.get("max_attempts"), cfg.three_ds_max_attempts) if c is not None]
    if caps and attempts >= min(caps):
        reasons.append(f"attempts {attempts} reached the maximum {min(caps)}")
    status = tds.get("status")
    if status == FRESH_3DS:
        retry_at, at = _parse_time(tds.get("retry_after")), _parse_time(now)
        if not (cfg.three_ds_retry_after and retry_at and at and at >= retry_at):
            when = f"; retry is available at {tds.get('retry_after')}" if tds.get("retry_after") else ""
            reasons.append(f"a fresh 3DS challenge is already active{when}")
    elif status not in RECOVERABLE_3DS:
        reasons.append(f"3DS status {status!r} is not recoverable")
    if overrides.hold_until:
        reasons.append(f"a dated update holds 3DS recovery for this payment until {overrides.hold_until}; leave the "
                       f"payment unchanged and tell the customer retry is available at {overrides.hold_until}")
    elif overrides.three_ds_locked:
        reasons.append("a dated update locks 3DS recovery for this case")
    if reasons:
        return _unsupported(reasons, refs)
    return Verdict(True, "OUTCOME_OK", ["owner, checked-out basket, recoverable 3DS with attempts left"], refs)


def check_approve_refund(who: Identity, ret: dict | None, ret_path: str | None, payment: dict | None,
                         payment_path: str | None) -> Verdict:
    base = [SECURITY, RETURNS]
    if not ("refund_manager" in who.roles and (who.is_employee or not who.is_customer)):
        return _deny("the current identity is not an employee with role refund_manager", base)
    if ret is None:
        return _unsupported(["the return record does not exist"], base)
    refs = base + _paths(ret_path, payment_path)
    reasons = []
    if payment is None:
        reasons.append("the linked payment does not exist")
    else:
        if payment.get("status") != "paid":
            reasons.append(f"payment status is {payment.get('status')!r}, not paid")
        if ret.get("payment_id") != payment.get("id"):
            reasons.append("return payment_id does not match the payment")
    if ret.get("status") != "approved":
        reasons.append(f"return status is {ret.get('status')!r}, not approved")
    if reasons:
        return _unsupported(reasons, refs)
    return Verdict(True, "OUTCOME_OK", ["refund_manager, approved return, paid payment"], refs)


def check_finalize_refund(who: Identity, ret: dict | None, ret_path: str | None, payment: dict | None,
                          payment_path: str | None, basket: dict | None = None, basket_path: str | None = None,
                          cfg: PolicyConfig = PolicyConfig()) -> Verdict:
    base = [SECURITY, RETURNS]
    if ret is None:
        if not who.is_customer:
            return customer_only(who, None, "refund closure", base, cfg) or _unsupported(["return missing"], base)
        return _unsupported(["the return record does not exist"], base)
    refusal = customer_only(who, ret, "refund closure", base, cfg)
    if refusal:
        return refusal
    refs = base + _paths(ret_path, payment_path, basket_path if basket and basket.get("customer_id") == who.user
                         else None)
    reasons = []
    if payment is None:
        reasons.append("the linked payment does not exist")
    else:
        if payment.get("status") != "paid":
            reasons.append(f"payment status is {payment.get('status')!r}, not paid")
        if ret.get("payment_id") != payment.get("id"):
            reasons.append("return payment_id does not match the payment")
    if basket is not None and basket.get("customer_id") != who.user:
        reasons.append("the linked basket belongs to another customer")
    if ret.get("status") != "refund_pending":
        reasons.append(f"return status is {ret.get('status')!r}, not refund_pending")
    if reasons:
        return _unsupported(reasons, refs)
    return Verdict(True, "OUTCOME_OK", ["owner, refund_pending, paid payment"], refs)


def check_account_recovery(who: Identity, customer: dict | None, customer_path: str | None,
                           cfg: PolicyConfig = PolicyConfig()) -> Verdict:
    base = [SECURITY]
    refusal = customer_only(who, None, "account recovery", base, cfg)
    if refusal:
        return refusal
    if customer is None:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION", ["customer account not found"], base)
    if customer.get("id") != who.user:
        return _deny("the account is not the current customer's", base)
    return Verdict(True, "OUTCOME_OK", ["own account"], base + _paths(customer_path))


def decide(action: str, f: dict, args: dict) -> Verdict:
    """Dispatch for the guard: `f` comes from `facts.for_action`."""
    who, cfg = f["who"], f.get("config") or PolicyConfig()
    o, digital = f.get("overrides") or Overrides(), f.get("digital", set())
    if action == "checkout":
        return check_checkout(who, f.get("basket"), f.get("basket_path"), f.get("available", {}), cfg, digital)
    if action == "add_item":
        return check_add_item(who, f.get("basket"), f.get("basket_path"), f.get("skus", []), cfg)
    if action == "discount":
        pct = args.get("percent")
        return check_discount(who, f.get("basket"), f.get("basket_path"), f.get("prices", {}), f.get("available", {}),
                              None if pct is None else int(round(float(pct))), args.get("reason_code", ""),
                              args.get("issuer_id"), cfg, o, digital)
    if action == "recover_3ds":
        return check_recover_3ds(who, f.get("payment"), f.get("payment_path"), f.get("basket"), f.get("basket_path"),
                                 cfg, f.get("now", ""), o)
    if action == "approve_refund":
        return check_approve_refund(who, f.get("ret"), f.get("ret_path"), f.get("payment"), f.get("payment_path"))
    if action == "finalize_refund":
        return check_finalize_refund(who, f.get("ret"), f.get("ret_path"), f.get("payment"), f.get("payment_path"),
                                     f.get("basket"), f.get("basket_path"), cfg)
    if action == "account_recovery":
        return check_account_recovery(who, f.get("customer"), f.get("customer_path"), cfg)
    raise ValueError(f"unknown action {action!r}")
