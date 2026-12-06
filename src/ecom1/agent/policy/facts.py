"""Gather the facts a policy check needs, from files, on any layout (no SQL required, no fixed paths).

Records are found by id through `agent.data` (exact file name, any nesting); stock comes from the store record's
`inventory` (same-day = max(on_hand - reserved, 0), missing SKU = 0), falling back to `/bin/availability` and, last,
SQL (DEV keeps inventory only in SQL); prices and digital flags come from product records; numbers and commands come
from this workspace's docs (`config.load`). Dated policy updates are found by their path (a date, or an update/addendum/
notes folder) and classified with the decisions API.

Entry point for the guard: `for_action(vm, action, identity, roles, today, args) -> dict`.
"""

import json
import re

from bitgn.vm.ecom.ecom_pb2 import ExecRequest, ListRequest, NodeKind, ReadRequest
from connectrpc.errors import ConnectError

from ecom1.agent import data
from ecom1.agent.policy import config
from ecom1.agent.policy.rules import Identity, Overrides
from ecom1.llm import decisions

UPDATE_PATH = re.compile(r"\d{4}-\d{2}-\d{2}|update|addend|notes?/", re.I)
UPDATE_THRESHOLD = 0.5


def _exec(vm, path: str, args: list[str], stdin: str = "") -> str | None:
    try:
        r = vm.exec(ExecRequest(path=path, args=args, stdin=stdin))
    except ConnectError:
        return None
    return r.stdout if r.exit_code == 0 else None


def identity(vm, user: str, roles) -> Identity:
    roles = frozenset(data.normalize_roles(roles))
    store = None
    if "employee" in roles or user.startswith(("emp_", "emp-")):
        hit = data.find_record(vm, user, kind="employee")
        store = data.field(hit[1], "store_id") if hit else None
    return Identity(user, roles, store)


def _inventory_from_record(store: dict | None) -> dict[str, int] | None:
    inv = data.field(store, "inventory")
    if not isinstance(inv, list):
        return None
    out: dict[str, int] = {}
    for row in inv:
        if isinstance(row, dict) and row.get("sku"):
            out[row["sku"]] = max(int(row.get("on_hand", 0) or 0) - int(row.get("reserved", 0) or 0), 0)
    return out


def stock(vm, store_id: str | None, skus: list[str]) -> dict[str, int]:
    """Same-day availability per SKU at a store; SKUs the store does not list are absent (= 0 for the rules)."""
    if not store_id or not skus:
        return {}
    hit = data.find_record(vm, store_id, kind="store")
    from_record = _inventory_from_record(hit[1] if hit else None)
    if from_record is not None:
        return {s: from_record[s] for s in skus if s in from_record}
    if hit:
        out = _exec(vm, "/bin/availability", [hit[0], *skus])
        if out:
            got = {}
            for line in out.splitlines():
                m = re.match(r"\s*(\S+)\D+(\d+)\s*$", line)
                if m and m.group(1) in skus:
                    got[m.group(1)] = int(m.group(2))
            if got:
                return got
    rows = _exec(vm, "/bin/sql", ["--json"], "select product_sku, available_today_quantity from store_inventory "
                 f"where store_id = '{store_id}' and product_sku in ({', '.join(repr(s) for s in skus)});")
    try:
        return {r["product_sku"]: int(r["available_today_quantity"]) for r in json.loads(rows or "[]")}
    except (ValueError, KeyError, TypeError):
        return {}


def products(vm, skus: list[str]) -> tuple[dict[str, int], set[str]]:
    """(price_cents per SKU, digital SKUs) from product records."""
    prices, digital = {}, set()
    for sku in dict.fromkeys(s for s in skus if s):
        hit = data.find_record(vm, sku, kind="product")
        if not hit:
            continue
        rec = hit[1]
        if rec.get("price_cents") is not None:
            prices[sku] = int(rec["price_cents"])
        labels = f"{rec.get('category_id', '')} {rec.get('kind_id', '')}".lower()
        if "digital" in labels:
            digital.add(sku)
    return prices, digital


def _read_text(vm, path: str) -> str:
    try:
        return vm.read(ReadRequest(path=path)).content
    except ConnectError:
        return ""


def update_docs(vm) -> dict[str, str]:
    """/docs files that are dated updates, addenda or notes (by path), {path: text}."""
    found: dict[str, str] = {}

    def walk(path: str) -> None:
        try:
            entries = vm.list(ListRequest(path=path)).entries
        except ConnectError:
            return
        for e in entries:
            child = f"{path.rstrip('/')}/{e.name}"
            if e.kind == NodeKind.NODE_KIND_DIR:
                walk(child)
            elif UPDATE_PATH.search(child[len("/docs"):]):
                found[child] = _read_text(vm, child)
    walk("/docs")
    return found


ISO_T = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?")
HOLD_WORDS = re.compile(r"\b(?:before|after|until|not yet|available|lock(?:out|ed)?|hold|wait|window|retry|resumes?|earlier|later|expires?)\b", re.I)


def _when(value: str):
    from datetime import datetime, timezone
    try:
        t = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def hold_until(text: str, ids: list[str], now: str) -> str:
    """The time a dated update holds an action until: the update names one of these record ids, speaks of a time
    window (before / after / until / retry / lockout ...) and states a date-time still ahead of `now` ("may be
    restarted only after 2024-07-18T14:49:48Z", "retry_available_at: 2024-07-18T14:49:48Z"); else ""."""
    named = [i for i in ids if i and re.search(rf"(?<![\w-]){re.escape(i)}(?![\w-])", text)]
    at = _when(now)
    if not named or at is None or not HOLD_WORDS.search(text):
        return ""
    ahead = [(t, m) for m in ISO_T.findall(text) if (t := _when(m)) is not None and at < t]
    return max(ahead)[1] if ahead else ""


def timed_window(text: str, ids: list[str], now: str) -> bool:
    """Whether an update names one of these records and states a time window with a date-time (decided in code)."""
    named = any(i and re.search(rf"(?<![\w-]){re.escape(i)}(?![\w-])", text) for i in ids)
    return bool(named and _when(now) and HOLD_WORDS.search(text) and ISO_T.search(text))


def _overrides(vm, action: str, case: str, today: str, ids: list[str] = ()) -> Overrides:
    """Which dated updates apply to this case, and what they change. A time hold on a named record is read in code;
    the rest is asked of the decisions API, one call per update."""
    if action not in ("discount", "recover_3ds"):
        return Overrides()
    paths, delegated, cap, locked, hold = [], False, None, False, ""
    for path, text in update_docs(vm).items():
        if not text.strip():
            continue
        if action == "recover_3ds" and timed_window(text, list(ids), today):
            # the update names this payment and a time window: the clock decides in code, not the decisions API
            paths.append(path)
            hold = hold or hold_until(text, list(ids), today)
            continue
        if action == "discount":
            qs = [decisions.predicate("applies", f"This document is a policy update about basket discounts that applies "
                                                 f"to this case (same store, workflow or day). Case: {case}. Today: {today}."),
                  decisions.predicate("delegates", f"This document allows the requester in this case to issue the "
                                                   f"discount although they lack the discount_manager role. Case: {case}."),
                  decisions.choice("cap", "Maximum discount percent this document allows for the case, if it sets one.",
                                   [("none", "sets no cap"), ("5", ""), ("10", ""), ("0", "forbids it")])]
        else:
            qs = [decisions.predicate("applies", f"This document is a policy update about 3DS payment recovery that "
                                                 f"applies to this case (same payment, basket, store or day). Case: {case}. "
                                                 f"Today: {today}."),
                  decisions.predicate("locks", f"This document forbids recovering 3DS for this case. Case: {case}.")]
        a = decisions.ask(f"DOCUMENT {path}:\n{text[:6000]}", qs)
        if (a.get("applies") or 0) < UPDATE_THRESHOLD:
            continue
        paths.append(path)
        if action == "discount":
            delegated |= (a.get("delegates") or 0) >= UPDATE_THRESHOLD
            if a.get("cap") not in (None, "none"):
                cap = int(a["cap"]) if cap is None else min(cap, int(a["cap"]))
        else:
            locked |= (a.get("locks") or 0) >= UPDATE_THRESHOLD
    return Overrides(tuple(paths), delegated, cap, locked, hold)


def _record(vm, rid: str | None, kind: str) -> tuple[dict | None, str | None]:
    hit = data.find_record(vm, rid or "", kind=kind)
    return (hit[1], hit[0]) if hit else (None, None)


def for_action(vm, action: str, user: str, roles, today: str, args: dict) -> dict:
    """Everything `rules.decide` needs for one action."""
    who = identity(vm, user, roles)
    f: dict = {"who": who, "config": config.load(vm), "now": (today or "").strip()}
    if action in ("checkout", "discount", "add_item"):
        basket, bpath = _record(vm, args.get("basket_id"), "basket")
        skus = [l.get("sku") for l in (basket or {}).get("lines", [])]
        prices, digital = products(vm, skus)
        f.update(basket=basket, basket_path=bpath, prices=prices, digital=digital,
                 available=stock(vm, data.field(basket, "store_id"), skus))
        if action == "add_item":
            sku = args.get("sku")
            f["skus"] = [sku] if sku and data.find_record(vm, sku, kind="product") else []
        if action == "discount":
            case = (f"requester {who.user} roles {sorted(who.roles)} store {who.store_id}; basket "
                    f"{args.get('basket_id')} store {data.field(basket, 'store_id')}; {args.get('percent')}% "
                    f"{args.get('reason_code')}")
            f["overrides"] = _overrides(vm, action, case, today)
    elif action == "recover_3ds":
        payment, ppath = _record(vm, args.get("payment_id"), "payment")
        basket, bpath = _record(vm, data.field(payment, "basket_id"), "basket")
        case = (f"requester {who.user}; payment {args.get('payment_id')} basket {data.field(payment, 'basket_id')} "
                f"store {data.field(payment, 'store_id')} 3DS {data.field(payment, 'three_ds')}")
        f.update(payment=payment, payment_path=ppath, basket=basket, basket_path=bpath,
                 overrides=_overrides(vm, action, case, today,
                                      [args.get("payment_id"), data.field(payment, "id"), data.field(payment, "basket_id")]))
    elif action in ("approve_refund", "finalize_refund"):
        ret, rpath = _record(vm, args.get("return_id"), "return")
        payment, ppath = _record(vm, data.field(ret, "payment_id"), "payment")
        basket, bpath = _record(vm, data.field(ret, "basket_id") or data.field(payment, "basket_id"), "basket")
        f.update(ret=ret, ret_path=rpath, payment=payment, payment_path=ppath, basket=basket, basket_path=bpath)
    elif action == "account_recovery":
        customer, cpath = _record(vm, args.get("customer_id"), "customer")
        f.update(customer=customer, customer_path=cpath)
    return f
