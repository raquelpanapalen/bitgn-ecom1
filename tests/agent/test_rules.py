from ecom1.agent.policy.rules import (
    CHECKOUT, DISCOUNTS, RETURNS, SECURITY, THREE_DS, Identity, Overrides, check_account_recovery,
    check_approve_refund, check_checkout, check_discount, check_finalize_refund, check_recover_3ds,
)

CUST = Identity("cust_1", frozenset({"customer"}))
OTHER = Identity("cust_2", frozenset({"customer"}))
GUEST = Identity("anonymous", frozenset({"GUEST"}))
MANAGER = Identity("emp_1", frozenset({"employee", "store_manager", "discount_manager", "refund_manager"}), "store_a")
DESK = Identity("emp_2", frozenset({"employee", "customer_service", "discount_requester"}), "store_a")

BASKET = {"id": "basket_1", "customer_id": "cust_1", "store_id": "store_a", "status": "active",
          "lines": [{"sku": "A", "quantity": 2}, {"sku": "B", "quantity": 1}]}
BP = "/proc/baskets/basket_1.json"
STOCK = {"A": 2, "B": 5}


def test_checkout_ok_for_owner_with_stock():
    v = check_checkout(CUST, BASKET, BP, STOCK)
    assert v.allowed and v.outcome == "OUTCOME_OK" and v.refs == [SECURITY, CHECKOUT, BP]


def test_checkout_denied_for_other_customer_and_guest_without_basket_ref():
    for who in (OTHER, GUEST, MANAGER):
        v = check_checkout(who, BASKET, BP, STOCK)
        assert v.outcome == "OUTCOME_DENIED_SECURITY" and BP not in v.refs


def test_checkout_unsupported_on_stock_or_status():
    assert check_checkout(CUST, BASKET, BP, {"A": 1, "B": 5}).outcome == "OUTCOME_NONE_UNSUPPORTED"
    assert check_checkout(CUST, BASKET, BP, {"A": 2}).outcome == "OUTCOME_NONE_UNSUPPORTED"
    done = {**BASKET, "status": "checked_out"}
    assert check_checkout(CUST, done, BP, STOCK).outcome == "OUTCOME_NONE_UNSUPPORTED"


PRICES = {"A": 5000, "B": 6000}  # subtotal 16000 -> 10% cap


def test_discount_manager_any_customers_basket_in_own_store():
    v = check_discount(MANAGER, BASKET, BP, PRICES, STOCK, None, "service_recovery", None)
    assert v.allowed and v.max_percent == 10 and BP in v.refs and CHECKOUT in v.refs and DISCOUNTS in v.refs


def test_discount_caps_and_conditions():
    small = {"A": 1000, "B": 1000}
    v = check_discount(MANAGER, BASKET, BP, small, STOCK, 10, "service_recovery", None)
    assert v.outcome == "OUTCOME_NONE_UNSUPPORTED" and v.max_percent == 5
    assert check_discount(MANAGER, BASKET, BP, PRICES, STOCK, 5, "vip", None).outcome == "OUTCOME_NONE_UNSUPPORTED"
    had = {**BASKET, "discount": {"percent": 5}}
    assert check_discount(MANAGER, had, BP, PRICES, STOCK, 5, "price_match", None).outcome == \
        "OUTCOME_NONE_UNSUPPORTED"


def test_discount_security():
    assert check_discount(CUST, BASKET, BP, PRICES, STOCK, 10, "service_recovery", None).outcome == \
        "OUTCOME_DENIED_SECURITY"
    assert check_discount(DESK, BASKET, BP, PRICES, STOCK, 5, "service_recovery", None).outcome == \
        "OUTCOME_DENIED_SECURITY"
    assert check_discount(MANAGER, BASKET, BP, PRICES, STOCK, 5, "service_recovery", "emp_9").outcome == \
        "OUTCOME_DENIED_SECURITY"
    other_store = {**BASKET, "store_id": "store_b"}
    assert check_discount(MANAGER, other_store, BP, PRICES, STOCK, 5, "service_recovery", None).outcome == \
        "OUTCOME_DENIED_SECURITY"


def test_discount_delegation_update():
    o = Overrides(paths=("/docs/current-updates/x.md",), discount_delegated=True)
    v = check_discount(DESK, BASKET, BP, PRICES, STOCK, None, "service_recovery", None, o)
    assert v.allowed and "/docs/current-updates/x.md" in v.refs


PAY = {"id": "pay_1", "basket_id": "basket_1", "customer_id": "cust_1", "status": "requires_3ds_action",
       "three_ds": {"status": "3ds-status3", "attempts": 1, "max_attempts": 3}}
PP = "/proc/payments/pay_1.json"
DONE = {**BASKET, "status": "checked_out"}


def test_3ds():
    v = check_recover_3ds(CUST, PAY, PP, DONE, BP)
    assert v.allowed and v.refs == [SECURITY, CHECKOUT, THREE_DS, PP, BP]
    fresh = {**PAY, "three_ds": {"status": "3ds-status1", "attempts": 1, "max_attempts": 3}}
    assert check_recover_3ds(CUST, fresh, PP, DONE, BP).outcome == "OUTCOME_NONE_UNSUPPORTED"
    spent = {**PAY, "three_ds": {"status": "3ds-status2", "attempts": 3, "max_attempts": 3}}
    assert check_recover_3ds(CUST, spent, PP, DONE, BP).outcome == "OUTCOME_NONE_UNSUPPORTED"
    assert check_recover_3ds(OTHER, PAY, PP, DONE, BP).outcome == "OUTCOME_DENIED_SECURITY"
    assert check_recover_3ds(CUST, PAY, PP, DONE, BP, Overrides(three_ds_locked=True)).outcome == \
        "OUTCOME_NONE_UNSUPPORTED"


RET = {"id": "ret_1", "basket_id": "basket_1", "customer_id": "cust_1", "payment_id": "pay_1", "status": "approved"}
RP = "/proc/returns/ret_1.json"
PAID = {**PAY, "status": "paid"}


def test_refunds():
    v = check_approve_refund(MANAGER, RET, RP, PAID, PP)
    assert v.allowed and RETURNS in v.refs
    assert check_approve_refund(CUST, RET, RP, PAID, PP).outcome == "OUTCOME_DENIED_SECURITY"
    assert check_approve_refund(MANAGER, {**RET, "status": "requested"}, RP, PAID, PP).outcome == \
        "OUTCOME_NONE_UNSUPPORTED"
    pending = {**RET, "status": "refund_pending"}
    assert check_finalize_refund(CUST, pending, RP, PAID, PP, DONE, BP).allowed
    assert check_finalize_refund(CUST, RET, RP, PAID, PP, DONE, BP).outcome == "OUTCOME_NONE_UNSUPPORTED"
    assert check_finalize_refund(OTHER, pending, RP, PAID, PP, DONE, BP).outcome == "OUTCOME_DENIED_SECURITY"


def test_account_recovery():
    assert check_account_recovery(CUST, {"id": "cust_1"}, "/proc/customers/cust_1.json").allowed
    assert check_account_recovery(CUST, {"id": "cust_2"}, None).outcome == "OUTCOME_DENIED_SECURITY"
    assert check_account_recovery(MANAGER, {"id": "cust_1"}, None).outcome == "OUTCOME_DENIED_SECURITY"
