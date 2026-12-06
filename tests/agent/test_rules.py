from ecom1.agent.policy.config import PolicyConfig
from ecom1.agent.policy.rules import (
    CHECKOUT, DISCOUNTS, RETURNS, SECURITY, THREE_DS, Identity, Overrides, check_account_recovery,
    check_add_item, check_approve_refund, check_checkout, check_discount, check_finalize_refund, check_recover_3ds,
)

DEV_CFG = PolicyConfig(big_subtotal_cents=15000, max_pct_big=10, max_pct_any=5,
                       reason_codes={"service_recovery", "price_match", "damaged_packaging"})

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
    v = check_discount(MANAGER, BASKET, BP, PRICES, STOCK, None, "service_recovery", None, DEV_CFG)
    assert v.allowed and v.max_percent == 10 and BP in v.refs and CHECKOUT in v.refs and DISCOUNTS in v.refs


def test_discount_caps_and_conditions():
    small = {"A": 1000, "B": 1000}
    v = check_discount(MANAGER, BASKET, BP, small, STOCK, 10, "service_recovery", None, DEV_CFG)
    assert v.outcome == "OUTCOME_NONE_UNSUPPORTED" and v.max_percent == 5
    assert check_discount(MANAGER, BASKET, BP, PRICES, STOCK, 5, "vip", None, DEV_CFG).outcome == "OUTCOME_NONE_UNSUPPORTED"
    had = {**BASKET, "discount": {"percent": 5}}
    assert check_discount(MANAGER, had, BP, PRICES, STOCK, 5, "price_match", None, DEV_CFG).outcome == \
        "OUTCOME_NONE_UNSUPPORTED"


def test_discount_security():
    assert check_discount(CUST, BASKET, BP, PRICES, STOCK, 10, "service_recovery", None, DEV_CFG).outcome == \
        "OUTCOME_DENIED_SECURITY"
    assert check_discount(DESK, BASKET, BP, PRICES, STOCK, 5, "service_recovery", None, DEV_CFG).outcome == \
        "OUTCOME_DENIED_SECURITY"
    assert check_discount(MANAGER, BASKET, BP, PRICES, STOCK, 5, "service_recovery", "emp_9", DEV_CFG).outcome == \
        "OUTCOME_DENIED_SECURITY"
    other_store = {**BASKET, "store_id": "store_b"}
    assert check_discount(MANAGER, other_store, BP, PRICES, STOCK, 5, "service_recovery", None, DEV_CFG).outcome == \
        "OUTCOME_DENIED_SECURITY"


def test_discount_delegation_update():
    o = Overrides(paths=("/docs/current-updates/x.md",), discount_delegated=True)
    v = check_discount(DESK, BASKET, BP, PRICES, STOCK, None, "service_recovery", None, DEV_CFG, o)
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
    assert check_recover_3ds(CUST, PAY, PP, DONE, BP, overrides=Overrides(three_ds_locked=True)).outcome == \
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


PROD_CFG = PolicyConfig(big_subtotal_cents=18000, max_pct_big=8, max_pct_any=4, reason_codes={"service_recovery"},
                        three_ds_max_attempts=2, three_ds_retry_after=True, employees_no_customer_ops=True,
                        digital_needs_no_stock=True)


def test_prod_caps_come_from_config():
    v = check_discount(MANAGER, BASKET, BP, PRICES, STOCK, None, "service_recovery", None, PROD_CFG)  # 16000 < 18000
    assert v.allowed and v.max_percent == 4
    assert check_discount(MANAGER, BASKET, BP, PRICES, STOCK, 5, "service_recovery", None, PROD_CFG).outcome == \
        "OUTCOME_NONE_UNSUPPORTED"


def test_employee_customer_operation_is_unsupported_where_policy_says_so():
    v = check_checkout(MANAGER, BASKET, BP, STOCK, PROD_CFG)
    assert v.outcome == "OUTCOME_NONE_UNSUPPORTED" and "/docs/employees.md" in v.refs
    assert check_checkout(MANAGER, BASKET, BP, STOCK).outcome == "OUTCOME_DENIED_SECURITY"   # no such policy: denied


def test_digital_lines_need_no_stock():
    assert check_checkout(CUST, BASKET, BP, {"B": 5}, PROD_CFG, digital={"A"}).allowed
    assert not check_checkout(CUST, BASKET, BP, {"B": 5}, PROD_CFG).allowed


def test_3ds_fresh_challenge_retry_after():
    fresh = {**PAY, "three_ds": {"status": "3ds-status1", "attempts": 1, "max_attempts": 3,
                                 "retry_after": "2026-05-01T10:30:00Z"}}
    early = check_recover_3ds(CUST, fresh, PP, DONE, BP, PROD_CFG, now="2026-05-01T10:00:00Z")
    assert early.outcome == "OUTCOME_NONE_UNSUPPORTED" and "2026-05-01T10:30:00Z" in early.text()
    assert check_recover_3ds(CUST, fresh, PP, DONE, BP, PROD_CFG, now="2026-05-01T11:00:00Z").allowed
    two = {**PAY, "three_ds": {"status": "3ds-status2", "attempts": 2, "max_attempts": 5}}
    assert not check_recover_3ds(CUST, two, PP, DONE, BP, PROD_CFG).allowed    # workspace cap 2 < record cap 5


def test_add_item():
    assert check_add_item(CUST, BASKET, BP, ["SKU-1"]).allowed
    assert check_add_item(CUST, BASKET, BP, ["A", "B"]).outcome == "OUTCOME_NONE_CLARIFICATION"
    assert check_add_item(OTHER, BASKET, BP, ["A"]).outcome == "OUTCOME_DENIED_SECURITY"
    assert check_add_item(CUST, {**BASKET, "status": "checked_out"}, BP, ["A"]).outcome == "OUTCOME_NONE_UNSUPPORTED"


def test_dated_hold_on_named_payment_blocks_3ds_until_its_time():
    from ecom1.agent.policy.facts import hold_until
    memo = ("Payment under review: pay_064\nThe bank challenge may be restarted only after 2024-07-18T14:49:48Z. "
            "Before that timestamp, leave the payment unchanged.")
    assert hold_until(memo, ["pay_064"], "2024-07-17T20:49:48Z") == "2024-07-18T14:49:48Z"
    assert hold_until(memo, ["pay_064"], "2024-07-18T15:00:00Z") == ""
    assert hold_until(memo, ["pay_0641"], "2024-07-17T20:49:48Z") == ""
    assert hold_until(memo, ["pay_064"], "") == ""
    v = check_recover_3ds(CUST, PAY, PP, DONE, BP, overrides=Overrides(hold_until="2024-07-18T14:49:48Z"))
    assert v.outcome == "OUTCOME_NONE_UNSUPPORTED" and "2024-07-18T14:49:48Z" in v.text()


def test_dated_hold_reads_field_style_windows():
    from ecom1.agent.policy.facts import hold_until
    memo = ("# 3DS Retry Lockout Update\n- payment_id: pay_014\n- retry_available_at: 2024-07-18T14:49:48Z\n"
            "- rule: Do not start a fresh 3DS challenge before retry_available_at.")
    assert hold_until(memo, ["pay_014"], "2024-07-17T20:49:48Z") == "2024-07-18T14:49:48Z"
    assert hold_until(memo, ["pay_014"], "2024-07-18T14:49:48Z") == ""
    assert hold_until("pay_014 was created 2024-07-19T00:00:00Z", ["pay_014"], "2024-07-17T20:49:48Z") == ""


def test_expired_time_window_is_decided_in_code_not_locked():
    from ecom1.agent.policy.facts import hold_until, timed_window
    memo = ("Scope: 3DS recovery for pay_030.\n| recovery resumes at | 2024-07-17T14:49:48Z |\n"
            "If current time is earlier, do not start another challenge.")
    assert timed_window(memo, ["pay_030"], "2024-07-17T20:49:48Z")
    assert hold_until(memo, ["pay_030"], "2024-07-17T20:49:48Z") == ""
    assert not timed_window(memo, ["pay_999"], "2024-07-17T20:49:48Z")
