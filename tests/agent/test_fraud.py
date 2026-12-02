"""Fraud review: the pure rules (agent/fraud.py) and the tool that loads SQL rows or an archive export."""

import json
from datetime import datetime, timedelta, timezone

from bitgn.vm.ecom.ecom_pb2 import ExecResponse

from ecom1.agent import fraud
from ecom1.agent.deps import TrialDeps
from ecom1.agent.tools.fraud import load_export, render
from tests.agent.test_agent import FakeVM, final, run

T0 = datetime(2025, 7, 8, 12, 0, tzinfo=timezone.utc)
CITY = {"vienna": (48.2187, 16.3929), "innsbruck": (47.2584, 11.3896), "graz": (47.0733, 15.4257),
        "brno": (49.2049, 16.5936), "linz": (48.3067, 14.2860)}


def pay(ref, cust, minutes, city, cents=1000, device="", method="", store=""):
    lat, lon = CITY[city]
    return fraud.Payment(ref=ref, customer=cust, device=device or f"d-{ref}", method=method or f"m-{ref}",
                         created=T0 + timedelta(minutes=minutes), lat=lat, lon=lon, amount_cents=cents,
                         store=store or city)


def test_impossible_travel_flags_both_ends_only():
    ps = [pay("a", "c1", 0, "vienna"), pay("b", "c1", 6, "innsbruck"),   # 390 km in 6 min: impossible
          pay("c", "c1", 600, "graz"),                                    # 10 h later: plausible
          pay("d", "c2", 0, "vienna"), pay("e", "c2", 300, "brno")]       # 110 km in 5 h: plausible
    rv = fraud.review(ps)
    assert [p.ref for p in rv.flagged] == ["a", "b"] and rv.total_cents == 2000


def test_travel_by_shared_device_or_card_across_customers():
    ps = [pay("a", "c1", 0, "vienna", device="dev1"), pay("b", "c2", 8, "innsbruck", device="dev1")]
    assert {p.ref for p in fraud.review(ps).flagged} == {"a", "b"}
    ps = [pay("a", "c1", 0, "vienna", method="card1"), pay("b", "c2", 8, "innsbruck", method="card1")]
    assert {p.ref for p in fraud.review(ps).flagged} == {"a", "b"}


def test_same_city_neighbouring_branches_are_not_travel():
    ps = [pay("a", "c1", 0, "vienna"), pay("b", "c1", 2, "vienna", store="vienna-2")]
    assert fraud.review(ps).flagged == []


def test_one_session_paying_three_branches_is_flagged_whatever_the_cards():
    cities = ["vienna", "graz", "linz", "brno"]
    reused = [pay(f"r{i}", "c1", i * 0.3, "vienna", method=f"card{i % 2}", store=f"s{c}")
              for i, c in enumerate(cities)]
    keyed = [pay(f"k{i}", "c2", i * 0.3, "vienna", method=f"card-new-{i}", store=f"s{c}")
             for i, c in enumerate(cities)]
    two = [pay(f"t{i}", "c3", i * 0.3, "vienna", store=c) for i, c in enumerate(["sa", "sb", "sa"])]
    rv = fraud.review(reused + keyed + two)
    assert {p.ref for p in rv.flagged} == {p.ref for p in reused + keyed}   # two branches in one sitting: not flagged
    assert {f.rule for f in rv.findings} == {"burst"}


def test_far_apart_seconds_later_is_travel_even_within_one_sitting():
    # E5-prod t035: Vienna, then Graz 13 s later, same customer: impossible, sitting or not; the Graz payment right
    # after belongs to the same compromised sitting; one five hours later starts a new one
    ps = [pay("a", "c1", 0, "vienna"), pay("b", "c1", 13 / 60, "graz"), pay("c", "c1", 20, "graz"),
          pay("d", "c1", 320, "graz")]
    assert {p.ref for p in fraud.review(ps).flagged} == {"a", "b", "c"}


def test_staffed_or_shared_in_store_terminals_are_not_reviewed():
    """A service desk keys orders for many branches; a kiosk is one device used by every walk-up customer."""
    import dataclasses
    desk = [dataclasses.replace(pay(r, "c1", i, c, device="desk1"), channel="service_desk")
            for i, (r, c) in enumerate([("a", "vienna"), ("b", "innsbruck"), ("c", "graz")])]
    kiosk = [dataclasses.replace(pay(r, f"k{i}", 4 * i, c, device="kiosk1"), channel="store_kiosk")
             for i, (r, c) in enumerate([("k", "vienna"), ("l", "linz")])]
    app = [dataclasses.replace(pay(r, "c2", i, c, device="phone"), channel="mobile_app")
           for i, (r, c) in enumerate([("x", "vienna"), ("y", "innsbruck")])]
    assert {p.ref for p in fraud.review(desk + kiosk + app).flagged} == {"x", "y"}


def test_one_personal_device_paying_for_three_accounts_within_the_hour():
    import dataclasses
    ps = [dataclasses.replace(pay(r, f"c{i}", 7 * i, "graz", device="phone1"), channel="web")
          for i, r in enumerate(["a", "b", "c"])]
    assert {p.ref for p in fraud.review(ps).flagged} == {"a", "b", "c"}
    two = ps[:2] + [dataclasses.replace(ps[2], customer="c0")]          # a household of two: not flagged
    assert fraud.review(two).flagged == []
    apart = [dataclasses.replace(p, created=p.created + timedelta(hours=3 * i)) for i, p in enumerate(ps)]
    assert fraud.review(apart).flagged == []


def test_eur_format():
    assert fraud.eur(2069600) == "EUR 20696.00" and fraud.eur(5) == "EUR 0.05"


def test_load_export_uses_row_refs():
    tsv = ("row_id\tarchive_payment_id\tcreated_at\tcustomer_ref\tstore_ref\tstore_city\tamount_cents\tcurrency\t"
           "payment_method_fingerprint\tdevice_fingerprint\tobserved_lat\tobserved_lon\tsku_summary\tarchive_channel\n"
           "AR-1\tap1\t2023-09-28T16:53:18Z\tc1\tst_v\tVienna\t2700\tEUR\tpm1\tdv1\t48.2187\t16.3929\tx\tweb\n"
           "AR-2\tap2\t2023-09-28T16:59:18Z\tc1\tst_i\tInnsbruck\t3300\tEUR\tpm1\tdv1\t47.2584\t11.3896\tx\tweb\n")
    vm = FakeVM({"/archive/e.tsv": tsv})
    ps = load_export(vm, "/archive/e.tsv")
    rv = fraud.review(ps)
    assert [p.ref for p in rv.flagged] == ["/archive/e.tsv#row=AR-1", "/archive/e.tsv#row=AR-2"]
    text = render(rv, "/archive/e.tsv")
    assert "EUR 60.00" in text and "/archive/e.tsv#row=AR-2" in text


def ledger_payment(i, cust, t, lat, lon, archived=None):
    rec = {"id": f"pay-{i:04d}", "customer_id": cust, "store_id": "store-x", "amount_cents": 1000, "currency": "EUR",
           "status": "paid", "created_at": t, "payment_method_fingerprint": f"pm-{cust}", "device_fingerprint": f"dev-{cust}",
           "observed_lat": lat, "observed_lon": lon}
    if archived is not None:
        rec["basket_archived"] = archived
    return json.dumps(rec)


def test_fraud_review_tool_reads_prod_style_nested_ledger(monkeypatch):
    """PROD keeps payments in /proc/payment-ledger/<customer>/pay-NNNN.json, multi-line, with no archived flag."""
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    vm = FakeVM({
        "/proc/payment-ledger/cust-0001/pay-0001.json": ledger_payment(1, "cust-0001", "2025-07-08T12:00:00Z", 48.2187, 16.3929),
        "/proc/payment-ledger/cust-0001/pay-0002.json": ledger_payment(2, "cust-0001", "2025-07-08T12:06:00Z", 47.2584, 11.3896),
        "/proc/payment-ledger/cust-0002/pay-0003.json": ledger_payment(3, "cust-0002", "2025-07-08T12:00:00Z", 48.2187, 16.3929),
    })
    deps = TrialDeps(vm=vm, task_text="Identify the fraudulent payment records from history.")
    _, returned = run(deps, [[("fraud_review", {})], final("pay-0001, pay-0002")])
    assert "2 payments flagged, total EUR 20.00" in returned
    assert "/proc/payment-ledger/cust-0001/pay-0002.json" in returned and "pay-0003" not in returned.split("Why")[0]
    assert deps.checks[-1]["loaded_from"] == "payment records" and deps.checks[-1]["payments"] == 3
    assert not [e for e in vm.execs if e[0] == "/bin/sql"]          # files only


def test_archived_flag_filters_when_present():
    from ecom1.agent.tools.fraud import load_payments
    vm = FakeVM({"/proc/payments/pay_1.json": ledger_payment(1, "c", "2025-07-08T12:00:00Z", 48.2, 16.4, True),
                 "/proc/payments/pay_2.json": ledger_payment(2, "c", "2025-07-08T12:06:00Z", 47.3, 11.4, False)})
    assert [p.ref for p in load_payments(TrialDeps(vm=vm, task_text="t"))] == ["/proc/payments/pay_1.json"]


def test_fraud_total_is_written_by_code():
    from ecom1.agent.answer.checks import fraud_total_message
    deps = TrialDeps(vm=FakeVM({}), task_text="t")
    deps.checks.append({"fraud_review": "/archive/x.tsv", "total_cents": 2269600})
    assert fraud_total_message(deps, "OUTCOME_OK", "EUR 226.96") == "EUR 22696.00"
    assert fraud_total_message(deps, "OUTCOME_OK", "EUR 22696.00") == "EUR 22696.00"
    assert fraud_total_message(deps, "OUTCOME_NONE_CLARIFICATION", "EUR 1.00") == "EUR 1.00"
