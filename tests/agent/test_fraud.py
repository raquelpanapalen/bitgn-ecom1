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


def test_session_gap_is_not_travel():
    # payments seconds apart are one session: no travel implied between them
    ps = [pay("a", "c1", 0, "vienna"), pay("b", "c1", 0.5, "innsbruck")]
    assert fraud.review(ps).flagged == []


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


def test_fraud_review_tool_pages_sql_and_reports(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    rows = [{"record_path": f"/proc/payments/pay_{i}.json", "customer_id": "c1", "device_fingerprint": "d1",
             "payment_method_fingerprint": "m1", "store_id": s, "payment_created_at": t,
             "observed_latitude": lat, "observed_longitude": lon, "payment_amount_cents": 1000}
            for i, (s, t, lat, lon) in enumerate([("v", "2025-07-08T12:00:00Z", 48.2187, 16.3929),
                                                  ("i", "2025-07-08T12:06:00Z", 47.2584, 11.3896)])]

    class SqlVM(FakeVM):
        def exec(self, req):
            self.execs.append((req.path, list(req.args), req.stdin))
            return ExecResponse(stdout=json.dumps(rows if "offset 0" in req.stdin else []))

    vm = SqlVM({})
    deps = TrialDeps(vm=vm, task_text="Identify the fraudulent payment records from history.")
    _, returned = run(deps, [[("fraud_review", {})], final("pay_0, pay_1", refs=[r["record_path"] for r in rows])])
    assert "2 payments flagged, total EUR 20.00" in returned and "/proc/payments/pay_1.json" in returned
    assert "is_archived_basket_reference = 1" in vm.execs[0][2] and "limit 100 offset 0" in vm.execs[0][2]
    assert deps.checks[-1]["fraud_review"] == "archived payments"


def test_payment_files_fallback_when_sql_is_down():
    from bitgn.vm.ecom.ecom_pb2 import ListResponse
    from ecom1.agent.tools.fraud import load_archived_payments

    def rec(i, t, lat, lon, archived=True):
        return json.dumps({"id": f"pay_{i}", "basket_archived": archived, "customer_id": "c1", "store_id": "s",
                           "amount_cents": 1000, "created_at": t, "payment_method_fingerprint": "m1",
                           "device_fingerprint": "d1", "observed_lat": lat, "observed_lon": lon})

    files = {"/proc/payments/pay_1.json": rec(1, "2025-07-08T12:00:00Z", 48.2187, 16.3929),
             "/proc/payments/pay_2.json": rec(2, "2025-07-08T12:06:00Z", 47.2584, 11.3896),
             "/proc/payments/pay_3.json": rec(3, "2025-07-08T12:07:00Z", 48.2187, 16.3929, archived=False),
             "/proc/payments/README.md": "# Payments"}

    class DownVM(FakeVM):
        def exec(self, req):
            return ExecResponse(stderr="PowerTools PROD MS SQL cluster is down. Wait 8 seconds and retry.", exit_code=1)

        def list(self, req):
            names = [p.rsplit("/", 1)[1] for p in self.files if p.startswith(req.path.rstrip("/") + "/")]
            return ListResponse(entries=[{"name": n} for n in names])

    payments, source = load_archived_payments(DownVM(files))
    assert source == "files" and sorted(p.ref for p in payments) == ["/proc/payments/pay_1.json",
                                                                       "/proc/payments/pay_2.json"]
    assert [p.ref for p in fraud.review(payments).flagged] == ["/proc/payments/pay_1.json", "/proc/payments/pay_2.json"]
