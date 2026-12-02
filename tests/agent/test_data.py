"""The data layer finds records by content and id, whatever the folder layout (DEV-style and PROD-style)."""

import json

from ecom1.agent import data
from tests.support.fake_vm import FakeVM

BASKET = {"id": "basket-0043", "customer_id": "cust-0104", "store_id": "store-a", "status": "active", "lines": []}
PAY = {"id": "pay-0004", "customer_id": "cust-0104", "amount_cents": 100, "status": "paid", "archived": True}
STORE = {"id": "store-a", "city": "Graz", "is_open": True, "lat": 1, "lon": 2, "inventory": []}
EMP = {"id": "emp-0060", "roles": ["employee"], "store_id": "store-a"}
PROD_STYLE = {
    "/proc/carts/cust-0104/basket-0043.json": json.dumps(BASKET, indent=2),
    "/proc/carts/cust-0200/basket-0050.json": json.dumps({**BASKET, "id": "basket-0050", "customer_id": "cust-0200"}),
    "/proc/payment-ledger/cust-0104/pay-0004.json": json.dumps(PAY),
    "/proc/locations/Graz/store-a.json": json.dumps(STORE),
    "/proc/staff/store-a/emp-0060.json": json.dumps(EMP),
    "/proc/checkout/payments/store-a/pay-0009.json": json.dumps({**PAY, "id": "pay-0009"}),
    "/proc/checkout/notes/n1.json": json.dumps({"id": "n1", "email": "x@y"}),
}
DEV_STYLE = {
    "/proc/baskets/basket_001.json": json.dumps({**BASKET, "id": "basket_001", "customer_id": "cust_001"}),
    "/proc/payments/pay_001.json": json.dumps({**PAY, "id": "pay_001", "basket_archived": False}),
    "/proc/stores/store_x.json": json.dumps({"ID": "store_x", "city": "Graz", "isOpen": True}),
    "/proc/catalog/cat/kind/fam/SKU-1.json": json.dumps({"sku": "SKU-1", "price_cents": 100}),
}


def test_discover_prod_style():
    lay = data.discover(FakeVM(PROD_STYLE))
    assert lay.of("basket") == ["/proc/carts"] and lay.of("store") == ["/proc/locations"]
    assert set(lay.of("payment")) == {"/proc/payment-ledger", "/proc/checkout/payments"}  # mixed container split
    assert lay.of("customer") == ["/proc/checkout/notes"]
    assert lay.kind_of_path("/proc/staff/store-a/emp-0060.json") == "employee"


def test_discover_dev_style():
    lay = data.discover(FakeVM(DEV_STYLE))
    assert lay.of("basket") == ["/proc/baskets"] and lay.of("product") == ["/proc/catalog"]


def test_find_record_nested_and_kind_checked():
    vm = FakeVM(PROD_STYLE)
    path, rec = data.find_record(vm, "basket-0043")
    assert path == "/proc/carts/cust-0104/basket-0043.json" and rec["status"] == "active"
    assert data.find_record(vm, "basket-0043", kind="payment") is None
    assert data.find_record(vm, "nope") is None


def test_records_scoped_by_nested_folder_and_filtered():
    vm = FakeVM(PROD_STYLE)
    lay = data.discover(vm)
    mine = data.records(vm, lay, "basket", where={"customer_id": "cust-0104"})
    assert [p for p, _ in mine] == ["/proc/carts/cust-0104/basket-0043.json"]
    assert len(data.records(vm, lay, "payment")) == 2


def test_field_aliases():
    assert data.field({"isOpen": True}, "is_open") is True
    assert data.field({"basket_archived": False}, "archived") is False
    assert data.field({"ID": "store_x"}, "id") == "store_x"
    assert data.field(None, "id", "dflt") == "dflt"
