"""Action and availability tools on a PROD-style workspace: nested layout, hyphen ids, /bin/refund, /bin/availability."""

import json

import pytest

from ecom1.agent.deps import TrialDeps
from tests.agent.test_agent import FakeVM, final, run

PROD_BINS = ("checkout", "discount", "payments", "refund", "availability", "sql", "jq", "cat", "date", "id")
STORE = json.dumps({"id": "store-graz-center", "city": "Graz", "is_open": True, "lat": 47.07, "lon": 15.44,
                    "inventory": [{"sku": "PT-A", "on_hand": 5, "reserved": 2}, {"sku": "PT-B", "on_hand": 1,
                                                                               "reserved": 3}]})
BASKET = json.dumps({"id": "basket-0043", "customer_id": "cust-0104", "store_id": "store-graz-center",
                     "status": "active", "created_at": "2026-04-22T00:35:14Z", "lines": [{"sku": "PT-A", "quantity": 1}]})
RETURN = json.dumps({"id": "return-0004", "payment_id": "pay-0004", "customer_id": "cust-0104", "status": "requested",
                     "reason_code": "damaged"})


def prod_vm(bins=PROD_BINS):
    return FakeVM({"/proc/locations/Graz/store-graz-center.json": STORE,
                   "/proc/carts/cust-0104/basket-0043.json": BASKET,
                   "/proc/return-workflows/cust-0104/return-0004.json": RETURN}, bins=bins)


@pytest.fixture(autouse=True)
def no_policy(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    from ecom1.agent.policy import guard
    monkeypatch.setattr(guard, "_module", lambda name: None)


def test_refund_uses_bin_refund_when_present_else_payments():
    vm = prod_vm()
    deps = TrialDeps(vm=vm, task_text="t", identity="emp-0060", roles=["employee", "refund_manager"])
    _, returned = run(deps, [[("approve_refund", {"return_id": "return-0004"})], final("ok")])
    assert ("/bin/refund", ["approve", "return-0004"]) in vm.execs
    assert "/proc/return-workflows/cust-0104/return-0004.json" in returned   # re-read wherever it lives
    dev = FakeVM({"/proc/returns/ret_004.json": RETURN.replace("return-0004", "ret_004")})
    run(TrialDeps(vm=dev, task_text="t"), [[("finalize_refund", {"return_id": "ret_004"})], final("ok")])
    assert ("/bin/payments", ["refund", "ret_004"]) in dev.execs


def test_missing_tool_is_reported_not_run():
    vm = prod_vm()
    _, returned = run(TrialDeps(vm=vm, task_text="t"),
                      [[("account_recovery", {"customer_id": "cust-0104", "email": "a@b.example"})], final("no")])
    assert "/bin/account-recovery does not exist in this workspace" in returned and vm.execs == []


def test_add_item_writes_the_nested_basket_record():
    vm = prod_vm()
    deps = TrialDeps(vm=vm, task_text="t", identity="cust-0104", roles=["customer"])
    run(deps, [[("add_item", {"basket_id": "basket-0043", "sku": "PT-A"})],
               [("add_item", {"basket_id": "basket-0043", "sku": "PT-C"})], final("ok")])
    lines = json.loads(vm.files["/proc/carts/cust-0104/basket-0043.json"])["lines"]
    assert lines == [{"sku": "PT-A", "quantity": 2}, {"sku": "PT-C", "quantity": 1}]
    assert deps.actions == ["add_item basket-0043 PT-A", "add_item basket-0043 PT-C"]


def test_availability_bin_or_store_inventory():
    vm = prod_vm()
    _, returned = run(TrialDeps(vm=vm, task_text="t"),
                      [[("availability", {"store": "store-graz-center", "skus": ["PT-A"]})], final("ok")])
    assert ("/bin/availability", ["/proc/locations/Graz/store-graz-center.json", "PT-A"]) in vm.execs
    no_bin = prod_vm(bins=("checkout", "date", "id"))
    _, returned = run(TrialDeps(vm=no_bin, task_text="t"),
                      [[("availability", {"store": "store-graz-center", "skus": ["PT-A", "PT-B", "PT-Z"]})],
                       final("ok")])
    assert "PT-A\t3" in returned and "PT-B\t0" in returned and "PT-Z\t0" in returned


def test_staff_identity_with_hyphen_id():
    assert TrialDeps(vm=prod_vm(), task_text="t", identity="emp-0060").is_staff
    assert not TrialDeps(vm=prod_vm(), task_text="t", identity="cust-0104", roles=["customer"]).is_staff


def test_denial_refs_use_discovered_kinds_on_prod_layout():
    from ecom1.agent.answer.checks import Answer, to_request
    vm = prod_vm()
    other = json.dumps({"id": "basket-0050", "customer_id": "cust-0999", "status": "active", "lines": []})
    vm.files["/proc/carts/cust-0999/basket-0050.json"] = other
    refs = ["/proc/carts/cust-0999/basket-0050.json", "/proc/carts/cust-0104/basket-0043.json",
            "/proc/locations/Graz/store-graz-center.json"]
    req = to_request(Answer(message="no", summary="", outcome="OUTCOME_DENIED_SECURITY", grounding_refs=refs),
                     TrialDeps(vm=vm, task_text="t", identity="cust-0104", roles=["customer"]))
    assert list(req.refs) == refs[1:] + ["/docs/security.md"]


def test_identity_roles_in_every_format():
    from ecom1.agent.deps import parse_identity
    assert parse_identity("user: emp-0013\nroles: RoleEmployee, RoleCustomerService, RoleRefundManager\n") == (
        "emp-0013", ["employee", "customer_service", "refund_manager"])
    assert parse_identity("user: emp_7\nroles: employee, store_manager") == ("emp_7", ["employee", "store_manager"])
    assert parse_identity("user: anonymous\nroles: GUEST") == ("anonymous", ["guest"])
