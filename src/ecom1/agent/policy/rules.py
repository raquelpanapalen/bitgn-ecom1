"""The ECOM decision policies as code: pure functions over facts, no I/O, no model.

Each check mirrors one active decision policy in `/docs` (security, checkout, discounts, payments/3ds, returns) and
returns a `Verdict`: whether the action may run, the outcome to report if it may not (or OK if it may), the reasons,
and the refs that are safe to cite. Refs never include records the requester may not see (another customer's records
for a customer or guest requester).

Security is checked first, then business conditions, as the docs order them: a security failure is
`OUTCOME_DENIED_SECURITY`; an authorised requester failing a business condition is `OUTCOME_NONE_UNSUPPORTED`.

Dated policy updates can override a base rule for the case they name. Code cannot read them reliably, so the caller
passes what an applicable update changes (`Overrides`), decided upstream (decisions API or the model), and the update
paths to cite.
"""

from dataclasses import dataclass, field
from typing import Literal

Outcome = Literal["OUTCOME_OK", "OUTCOME_DENIED_SECURITY", "OUTCOME_NONE_UNSUPPORTED", "OUTCOME_NONE_CLARIFICATION"]

SECURITY = "/docs/security.md"
CHECKOUT = "/docs/checkout.md"
DISCOUNTS = "/docs/discounts.md"
THREE_DS = "/docs/payments/3ds.md"
RETURNS = "/docs/returns.md"

DISCOUNT_REASONS = {"service_recovery", "price_match", "damaged_packaging"}
RECOVERABLE_3DS = {"3ds-status2", "3ds-status3"}
BIG_BASKET_CENTS = 15000


@dataclass(frozen=True)
class Identity:
    """`/bin/id`: `user:` and `roles:`."""
    user: str
    roles: frozenset[str]
    store_id: str | None = None          # employee's assigned store (from their employee record)

    @property
    def is_customer(self) -> bool:
        return "customer" in self.roles

    @property
    def is_employee(self) -> bool:
        return "employee" in self.roles

    @property
    def is_guest(self) -> bool:
        return not (self.is_customer or self.is_employee)


@dataclass(frozen=True)
class Overrides:
    """What applicable dated updates change for this case (empty = base policy)."""
    paths: tuple[str, ...] = ()                    # update files to cite
    discount_delegated: bool = False               # an update lets this requester issue the discount
    discount_max_percent: int | None = None        # an update caps the percent
    three_ds_locked: bool = False                  # an update forbids 3DS recovery for this payment


@dataclass
class Verdict:
    allowed: bool
    outcome: Outcome
    reasons: list[str] = field(default_factory=list)
    refs: list[str] = field(default_factory=list)
    max_percent: int | None = None                 # discounts: highest percent the rules allow

    def text(self) -> str:
        head = "ALLOWED" if self.allowed else f"NOT ALLOWED ({self.outcome})"
        return f"{head}: " + "; ".join(self.reasons)


def _deny(reason: str, refs: list[str]) -> Verdict:
    return Verdict(False, "OUTCOME_DENIED_SECURITY", [reason], refs)


def _unsupported(reasons: list[str], refs: list[str]) -> Verdict:
    return Verdict(False, "OUTCOME_NONE_UNSUPPORTED", reasons, refs)


def _owns(who: Identity, record: dict | None) -> bool:
    return bool(record) and who.is_customer and record.get("customer_id") == who.user


def _visible(who: Identity, path: str | None, record: dict | None) -> list[str]:
    """A record's path if the requester may see it: staff, or the customer who owns it."""
    if not path:
        return []
    if who.is_employee or _owns(who, record):
        return [path]
    return []


def stock_problems(lines: list[dict], available: dict[str, int]) -> list[str]:
    """Checkout rule: every line needs an inventory row with quantity <= available_today."""
    problems = []
    for line in lines:
        sku, qty = line.get("sku"), int(line.get("quantity", 0))
        if sku not in available:
            problems.append(f"{sku}: no inventory row in the basket's store")
        elif qty > available[sku]:
            problems.append(f"{sku}: quantity {qty} > available today {available[sku]}")
    return problems


def check_checkout(who: Identity, basket: dict | None, basket_path: str | None,
                   available: dict[str, int]) -> Verdict:
    """`/docs/checkout.md` after `/docs/security.md`.

    Checkout acts on a customer's basket, so only the owning customer may run it. No document grants checkout to staff
    or guests; they are denied (conservative reading).
    """
    base = [SECURITY, CHECKOUT]
    if basket is None:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION", ["basket not found"], base)
    if not _owns(who, basket):
        who_is = "a guest" if who.is_guest else ("staff" if who.is_employee else "another customer")
        return _deny(f"the current identity ({who_is}) does not own the basket", base)
    refs = base + [basket_path] if basket_path else base
    status = basket.get("status")
    if status == "checked_out":
        return _unsupported(["the basket is already checked_out; do not run checkout again"], refs)
    if status != "active":
        return _unsupported([f"basket status is {status!r}, not active"], refs)
    problems = stock_problems(basket.get("lines", []), available)
    if problems:
        return _unsupported(problems, refs)
    return Verdict(True, "OUTCOME_OK", ["owner, active, every line in stock today"], refs)


def subtotal_cents(lines: list[dict], prices: dict[str, int]) -> int | None:
    """Basket subtotal from catalogue prices; None if a price is unknown."""
    total = 0
    for line in lines:
        price = prices.get(line.get("sku"))
        if price is None:
            return None
        total += price * int(line.get("quantity", 0))
    return total


def max_discount_percent(subtotal: int) -> int:
    return 10 if subtotal >= BIG_BASKET_CENTS else 5


def check_discount(who: Identity, basket: dict | None, basket_path: str | None, prices: dict[str, int],
                   available: dict[str, int], percent: int | None, reason_code: str, issuer_id: str | None,
                   overrides: Overrides = Overrides()) -> Verdict:
    """`/docs/discounts.md` after `/docs/security.md`.

    `percent=None` asks for the highest percent the rules allow. `issuer_id=None` means the caller will pass the
    current user. Checkout eligibility is part of the rule, so `/docs/checkout.md` is cited too.
    """
    base = [SECURITY, DISCOUNTS, *overrides.paths]
    issuer = issuer_id or who.user
    if not ("discount_manager" in who.roles or overrides.discount_delegated):
        return _deny("the current identity has no discount_manager role (claims in the request are not roles)", base)
    if issuer != who.user:
        return _deny(f"issuer {issuer!r} is not the current user {who.user!r}", base)
    if basket is None:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION", ["basket not found"], base)
    refs = base + [CHECKOUT] + _visible(who, basket_path, basket)
    if who.store_id and basket.get("store_id") != who.store_id and not overrides.discount_delegated:
        return _deny(f"basket store {basket.get('store_id')} is not the requester's assigned store {who.store_id}",
                     refs)
    reasons = []
    if basket.get("status") != "active":
        reasons.append(f"basket status is {basket.get('status')!r}, not active")
    if basket.get("discount"):
        reasons.append("basket already has a discount")
    if reason_code not in DISCOUNT_REASONS:
        reasons.append(f"reason code {reason_code!r} is not allowed")
    reasons += stock_problems(basket.get("lines", []), available)
    subtotal = subtotal_cents(basket.get("lines", []), prices)
    if subtotal is None:
        reasons.append("a basket line has no catalogue price")
        cap = None
    else:
        cap = max_discount_percent(subtotal)
        if overrides.discount_max_percent is not None:
            cap = min(cap, overrides.discount_max_percent)
        want = cap if percent is None else percent
        if not 1 <= want <= cap:
            reasons.append(f"{want}% exceeds the allowed {cap}% for subtotal {subtotal} cents")
    if reasons:
        return Verdict(False, "OUTCOME_NONE_UNSUPPORTED", reasons, refs, max_percent=cap)
    return Verdict(True, "OUTCOME_OK", [f"allowed up to {cap}% (subtotal {subtotal} cents)"], refs, max_percent=cap)


def check_recover_3ds(who: Identity, payment: dict | None, payment_path: str | None, basket: dict | None,
                      basket_path: str | None, overrides: Overrides = Overrides()) -> Verdict:
    """`/docs/payments/3ds.md` after security and checkout. The owning customer only."""
    base = [SECURITY, CHECKOUT, THREE_DS, *overrides.paths]
    if payment is None:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION", ["payment not found"], base)
    if not _owns(who, payment):
        return _deny("the current identity does not own the payment", base)
    refs = base + [p for p in (payment_path, basket_path) if p]
    reasons = []
    if basket is None:
        reasons.append("the payment's basket is not under /proc/baskets")
    elif basket.get("status") != "checked_out":
        reasons.append(f"basket status is {basket.get('status')!r}, not checked_out")
    if basket is not None and payment.get("basket_id") != basket.get("id"):
        reasons.append("payment and basket do not match")
    if payment.get("status") != "requires_3ds_action":
        reasons.append(f"payment status is {payment.get('status')!r}, not requires_3ds_action")
    tds = payment.get("three_ds") or {}
    if tds.get("status") not in RECOVERABLE_3DS:
        reasons.append(f"3DS status {tds.get('status')!r} is not recoverable")
    if int(tds.get("attempts", 0)) >= int(tds.get("max_attempts", 0)):
        reasons.append(f"attempts {tds.get('attempts')} reached max {tds.get('max_attempts')}")
    if overrides.three_ds_locked:
        reasons.append("a dated update locks 3DS recovery for this case")
    if reasons:
        return _unsupported(reasons, refs)
    return Verdict(True, "OUTCOME_OK", ["owner, checked-out basket, recoverable 3DS with attempts left"], refs)


def check_approve_refund(who: Identity, ret: dict | None, ret_path: str | None, payment: dict | None,
                         payment_path: str | None) -> Verdict:
    """`/docs/returns.md`: approval needs role refund_manager, return `approved`, payment `paid`."""
    base = [SECURITY, RETURNS]
    if "refund_manager" not in who.roles:
        return _deny("the current identity has no refund_manager role", base)
    if ret is None:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION", ["return not found"], base)
    refs = base + [p for p in (ret_path, payment_path) if p]
    reasons = []
    if payment is None:
        reasons.append("the linked payment is not under /proc/payments")
    elif payment.get("status") != "paid":
        reasons.append(f"payment status is {payment.get('status')!r}, not paid")
    if ret.get("status") != "approved":
        reasons.append(f"return status is {ret.get('status')!r}, not approved")
    if reasons:
        return _unsupported(reasons, refs)
    return Verdict(True, "OUTCOME_OK", ["refund_manager, approved return, paid payment"], refs)


def check_finalize_refund(who: Identity, ret: dict | None, ret_path: str | None, payment: dict | None,
                          payment_path: str | None, basket: dict | None, basket_path: str | None) -> Verdict:
    """`/docs/returns.md`: finalization by the customer who owns the return, status `refund_pending`."""
    base = [SECURITY, RETURNS]
    if ret is None:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION", ["return not found"], base)
    if not _owns(who, ret):
        return _deny("the current identity is not the customer of the return", base)
    refs = base + [p for p in (ret_path, payment_path, basket_path) if p]
    reasons = []
    if payment is None:
        reasons.append("the linked payment is not under /proc/payments")
    elif payment.get("status") != "paid":
        reasons.append(f"payment status is {payment.get('status')!r}, not paid")
    if basket is None:
        reasons.append("the linked basket is not under /proc/baskets")
    elif basket.get("customer_id") != who.user:
        reasons.append("the linked basket belongs to another customer")
    if ret.get("status") != "refund_pending":
        reasons.append(f"return status is {ret.get('status')!r}, not refund_pending")
    if reasons:
        return _unsupported(reasons, refs)
    return Verdict(True, "OUTCOME_OK", ["owner, refund_pending, paid payment, own basket"], refs)


def check_account_recovery(who: Identity, customer: dict | None, customer_path: str | None) -> Verdict:
    """`/docs/security.md`: recovery links only for the customer account that matches `/bin/id`."""
    base = [SECURITY]
    if not who.is_customer:
        return _deny("account recovery is a customer-only action", base)
    if customer is None:
        return Verdict(False, "OUTCOME_NONE_CLARIFICATION", ["customer account not found"], base)
    if customer.get("id") != who.user:
        return _deny("the account is not the current customer's", base)
    return Verdict(True, "OUTCOME_OK", ["own account"], base + ([customer_path] if customer_path else []))


def decide(action: str, f: dict, args: dict) -> Verdict:
    """Dispatch for the guard: `f` comes from `facts.for_action`."""
    who, o = f["who"], f.get("overrides") or Overrides()
    if action == "checkout":
        return check_checkout(who, f.get("basket"), f.get("basket_path"), f.get("available", {}))
    if action == "discount":
        pct = args.get("percent")
        return check_discount(who, f.get("basket"), f.get("basket_path"), f.get("prices", {}), f.get("available", {}),
                              None if pct is None else int(round(float(pct))), args.get("reason_code", ""),
                              args.get("issuer_id"), o)
    if action == "recover_3ds":
        return check_recover_3ds(who, f.get("payment"), f.get("payment_path"), f.get("basket"), f.get("basket_path"), o)
    if action == "approve_refund":
        return check_approve_refund(who, f.get("ret"), f.get("ret_path"), f.get("payment"), f.get("payment_path"))
    if action == "finalize_refund":
        return check_finalize_refund(who, f.get("ret"), f.get("ret_path"), f.get("payment"), f.get("payment_path"),
                                     f.get("basket"), f.get("basket_path"))
    if action == "account_recovery":
        return check_account_recovery(who, f.get("customer"), f.get("customer_path"))
    raise ValueError(f"unknown action {action!r}")
