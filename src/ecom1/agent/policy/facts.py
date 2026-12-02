"""Gather the facts a policy check needs, in code: SQL for `record_path`, then the record files (files are the truth;
SQL lags behind after actions). Dated `/docs` updates are found in code and classified with the decisions API.

Entry point for the guard: `for_action(vm, action, identity, roles, today, args) -> dict`.
"""

import json

from bitgn.vm.ecom.ecom_pb2 import ExecRequest, ListRequest, NodeKind, ReadRequest
from connectrpc.errors import ConnectError

from ecom1.llm import decisions
from ecom1.agent.policy.rules import Identity, Overrides

# The shared /docs set (identical in every workspace); anything else under /docs is a dated update or addendum.
BASE_DOCS = {
    "/docs/README.md", "/docs/security.md", "/docs/checkout.md", "/docs/discounts.md", "/docs/payments/3ds.md",
    "/docs/returns.md", "/docs/os-and-tooling-incidents-and-workarounds.md",
    "/docs/merchant-continuity-and-critical-incidents.md", "/docs/powertools-agentic-os-origin-story.md",
    "/docs/store-associate-exception-handbook.md", "/docs/warehouse-systems-migration-runbook.md",
}
UPDATE_THRESHOLD = 0.5


def _q(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def sql_rows(vm, query: str) -> list[dict]:
    try:
        r = vm.exec(ExecRequest(path="/bin/sql", args=["--json"], stdin=query))
        data = json.loads(r.stdout or "[]")
    except (ConnectError, ValueError):
        return []
    return data if isinstance(data, list) else data.get("rows", [])


def read_json(vm, path: str | None) -> dict | None:
    if not path:
        return None
    try:
        return json.loads(vm.read(ReadRequest(path=path)).content)
    except (ConnectError, ValueError):
        return None


def read_text(vm, path: str) -> str:
    try:
        return vm.read(ReadRequest(path=path)).content
    except ConnectError:
        return ""


def record(vm, table: str, key: str, value: str) -> tuple[dict | None, str | None]:
    """(file content, record_path) for one row, or (None, None)."""
    rows = sql_rows(vm, f"select record_path from {table} where {key} = {_q(value)};")
    path = rows[0].get("record_path") if rows else None
    return read_json(vm, path), path


def identity(vm, user: str, roles) -> Identity:
    store = None
    if user.startswith("emp_"):
        rows = sql_rows(vm, f"select store_id from employee_accounts where employee_id = {_q(user)};")
        store = rows[0].get("store_id") if rows else None
    return Identity(user, frozenset(r.strip() for r in roles), store)


def stock(vm, store_id: str | None, skus: list[str]) -> dict[str, int]:
    if not store_id or not skus:
        return {}
    rows = sql_rows(vm, "select product_sku, available_today_quantity from store_inventory where store_id = "
                        f"{_q(store_id)} and product_sku in ({', '.join(_q(s) for s in skus)});")
    return {r["product_sku"]: int(r["available_today_quantity"]) for r in rows}


def prices(vm, skus: list[str]) -> dict[str, int]:
    if not skus:
        return {}
    rows = sql_rows(vm, f"select product_sku, price_cents from product_variants where product_sku in "
                        f"({', '.join(_q(s) for s in skus)});")
    return {r["product_sku"]: int(r["price_cents"]) for r in rows}


def update_docs(vm) -> dict[str, str]:
    """Every /docs file outside the shared base set: dated updates, addenda, notes. {path: text}."""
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
            elif child not in BASE_DOCS and not e.name.lower() == "readme.md":
                found[child] = read_text(vm, child)
    walk("/docs")
    return found


def _overrides(vm, action: str, case: str, today: str) -> Overrides:
    """Which dated updates apply to this case, and what they change (decisions API, one call per update)."""
    if action not in ("discount", "recover_3ds"):
        return Overrides()
    paths, delegated, cap, locked = [], False, None, False
    for path, text in update_docs(vm).items():
        if not text.strip():
            continue
        if action == "discount":
            qs = [decisions.predicate("applies", f"This document is a policy update about basket discounts that applies to "
                                              f"this case (same store, workflow or day). Case: {case}. Today: {today}."),
                  decisions.predicate("delegates", f"This document allows the requester in this case to issue the discount "
                                                f"although they lack the discount_manager role. Case: {case}."),
                  decisions.choice("cap", "Maximum discount percent this document allows for the case, if it sets one.",
                                [("none", "sets no cap"), ("5", ""), ("10", ""), ("0", "forbids it")])]
        else:
            qs = [decisions.predicate("applies", f"This document is a policy update about 3DS payment recovery that applies "
                                              f"to this case (same payment, basket, store or day). Case: {case}. "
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
    return Overrides(tuple(paths), delegated, cap, locked)


def for_action(vm, action: str, user: str, roles, today: str, args: dict) -> dict:
    """Everything `rules.decide` needs for one action."""
    who = identity(vm, user, roles)
    f: dict = {"who": who}
    if action in ("checkout", "discount"):
        basket, bpath = record(vm, "shopping_baskets", "basket_id", args.get("basket_id", ""))
        skus = [l.get("sku") for l in (basket or {}).get("lines", [])]
        f.update(basket=basket, basket_path=bpath, available=stock(vm, (basket or {}).get("store_id"), skus))
        if action == "discount":
            f["prices"] = prices(vm, skus)
            case = (f"requester {who.user} roles {sorted(who.roles)} store {who.store_id}; basket "
                    f"{args.get('basket_id')} store {(basket or {}).get('store_id')}; {args.get('percent')}% "
                    f"{args.get('reason_code')}")
            f["overrides"] = _overrides(vm, action, case, today)
    elif action == "recover_3ds":
        payment, ppath = record(vm, "payment_transactions", "payment_id", args.get("payment_id", ""))
        basket, bpath = record(vm, "shopping_baskets", "basket_id", (payment or {}).get("basket_id", ""))
        case = (f"requester {who.user}; payment {args.get('payment_id')} basket {(payment or {}).get('basket_id')} "
                f"store {(payment or {}).get('store_id')} 3DS {(payment or {}).get('three_ds')}")
        f.update(payment=payment, payment_path=ppath, basket=basket, basket_path=bpath,
                 overrides=_overrides(vm, action, case, today))
    elif action in ("approve_refund", "finalize_refund"):
        ret, rpath = record(vm, "return_requests", "return_id", args.get("return_id", ""))
        payment, ppath = record(vm, "payment_transactions", "payment_id", (ret or {}).get("payment_id", ""))
        basket, bpath = record(vm, "shopping_baskets", "basket_id", (ret or {}).get("basket_id", ""))
        f.update(ret=ret, ret_path=rpath, payment=payment, payment_path=ppath, basket=basket, basket_path=bpath)
    elif action == "account_recovery":
        customer, cpath = record(vm, "customer_accounts", "customer_id", args.get("customer_id", ""))
        f.update(customer=customer, customer_path=cpath)
    return f
