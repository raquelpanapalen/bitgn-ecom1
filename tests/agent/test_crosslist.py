"""Crosslist reports: policy parsing, spec matching, availability arithmetic, and the tool end to end."""

import json

from ecom1.agent import crosslist
from ecom1.agent.deps import TrialDeps
from tests.agent.test_agent import FakeVM, final, run

POLICY = """# Purchase Request Crosslist

For exact matches, use `match_status` exactly `exact`. If a requested spec conflicts with the catalogue product,
do not substitute another item. Use `match_status` exactly `property_mismatch`, leave `matched_sku` blank.

Use these `reason` values exactly:

- `requested properties do not exactly match catalogue product`
- `target branch is closed today`
- `exact property match; requested quantity available today`
- `exact property match; branch has insufficient same-day stock`

Report columns must be exactly:

```text
line_no, competitor_code, requested_description, requested_qty, branch_id, branch_open, match_status, matched_sku, matched_product_name, available_today, fulfillable_qty, short_qty, reason
```
"""


def test_policy_parsed_from_the_workspace_doc():
    pol = crosslist.parse_policy(POLICY.replace("has insufficient same-day stock", "is short of same-day stock"))
    assert pol.columns[0] == "line_no" and pol.columns[-1] == "reason" and len(pol.columns) == 13
    assert pol.reasons["short"] == "exact property match; branch is short of same-day stock"
    assert (pol.exact_status, pol.mismatch_status) == ("exact", "property_mismatch")


def test_spec_matching_normalises_labels_and_values():
    props = {"intake_l_min": 270, "oil_free": False, "diameter_range_mm": "3-12", "battery_platform": "Metabo CAS 18V"}
    assert crosslist.spec_mismatches({"intake l min": "270", "oil free": "false", "diameter range mm": "3-12",
                                      "battery platform": "metabo cas 18v"}, props) == []
    assert crosslist.spec_mismatches({"intake l min": "240", "wheels": "true"}, props) == [
        "intake l min=240 (catalogue: 270)", "wheels=true (catalogue: absent)"]


def test_rows_follow_the_availability_rules():
    pol = crosslist.parse_policy(POLICY)
    product = {"name": "Kit A", "properties": {"size": "m"}}
    line = crosslist.Line(1, "C-1", 5, "kit a", "PT-A", {"size": "m"})
    r, _ = crosslist.row(line, product, crosslist.Branch("s1", True, {"PT-A": 9}), pol)
    assert (r["match_status"], r["available_today"], r["fulfillable_qty"], r["short_qty"]) == ("exact", 9, 5, 0)
    assert r["reason"] == "exact property match; requested quantity available today"
    r, _ = crosslist.row(line, product, crosslist.Branch("s1", False, {"PT-A": 9}), pol)
    assert (r["fulfillable_qty"], r["reason"]) == (0, "target branch is closed today")
    r, _ = crosslist.row(line, product, crosslist.Branch("s1", True, {}), pol)
    assert (r["available_today"], r["short_qty"]) == (0, 5)
    bad = crosslist.Line(1, "C-1", 5, "kit a", "PT-A", {"size": "l"})
    r, mism = crosslist.row(bad, product, crosslist.Branch("s1", True, {"PT-A": 9}), pol)
    assert (r["match_status"], r["matched_sku"], r["requested_description"]) == ("property_mismatch", "", "Kit A")
    assert mism


def test_build_crosslist_tool_writes_the_named_export(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    vm = FakeVM({"/docs/purchase-request-crosslist.md": POLICY,
                 "/proc/locations/Graz/store-graz-center.json": json.dumps(
                     {"id": "store-graz-center", "name": "PowerTools Graz Center", "is_open": True, "lat": 1, "lon": 2,
                      "inventory": [{"sku": "PT-A", "on_hand": 4, "reserved": 1}]}),
                 "/proc/catalog/B/PT-A.json": json.dumps({"sku": "PT-A", "price_cents": 1, "name": "Kit A",
                                                           "properties": {"size": "m"}})})
    deps = TrialDeps(vm=vm, task_text="create a TSV crosslist report at /exports/x.tsv from /uploads/o.txt")
    line = {"line_no": 1, "competitor_code": "C-1", "requested_qty": 5, "description": "kit a", "sku": "PT-A",
            "specs": {"size": "m"}}
    _, returned = run(deps, [[("build_crosslist", {"export_path": "/exports/x.tsv", "branch": "PowerTools Graz Center",
                                                   "lines": [line]})], final("/exports/x.tsv")])
    rows = vm.files["/exports/x.tsv"].splitlines()
    assert rows[0].startswith("line_no\tcompetitor_code") and rows[1].split("\t")[9:12] == ["3", "3", "2"]
    _, refused = run(TrialDeps(vm=vm, task_text="no export named here"),
                     [[("build_crosslist", {"export_path": "/exports/y.tsv", "branch": "x", "lines": [line]})],
                      final("no")])
    assert "not a path the request names" in refused and "/exports/y.tsv" not in vm.files
    slip = TrialDeps(vm=vm, task_text="create a TSV crosslist report at /exports/crosslist-htW8EEvT.tsv from /uploads/o.txt")
    run(slip, [[("build_crosslist", {"export_path": "/exports/crosslist-htW8EEv.tsv", "branch": "PowerTools Graz Center",
                                     "lines": [line]})], final("/exports/crosslist-htW8EEvT.tsv")])
    assert "/exports/crosslist-htW8EEvT.tsv" in vm.files and "/exports/crosslist-htW8EEv.tsv" not in vm.files
