"""Dispatch planning: routes, capacity and priority, the profit trade-off, and the tool end to end."""

import json

import pytest

from ecom1.agent import dispatch
from ecom1.agent.deps import TrialDeps
from tests.agent.test_agent import FakeVM, final, run

LANES = """lane_id\tfrom\tto\tcapacity\teta\tcost_cents\tdelay_hint
a-h\ta\thub\t1\t1\t100\tdelays unlikely; short when delayed
h-b\thub\tb\t1\t1\t100\tdelays unlikely; short when delayed
a-b\ta\tb\t1\t6\t900\tdelays likely; long when delayed
"""
PACKAGES = """package_id\tsku\tproduct_ref\tfrom_store_id\tfrom_store_ref\tto_store_id\tto_store_ref\tdue_time\tmargin_cents\treason
P1\tX\t-\ta\t-\tb\t-\t3\t5000\tr
P2\tX\t-\ta\t-\tb\t-\t3\t900\tr
"""


def test_expected_delay_from_hint():
    assert dispatch.expected_delay("delays unlikely; short when delayed") == pytest.approx(0.15)
    assert dispatch.expected_delay("delays often; long when delayed") == pytest.approx(3.0)


def test_routes_connect_and_prefer_fast():
    lanes = dispatch.parse_lanes(LANES)
    rs = dispatch.routes(lanes, "a", "b")
    assert [[l.id for l in r] for r in rs] == [["a-h", "h-b"], ["a-b"]]


def test_scarce_capacity_goes_to_the_higher_margin_package():
    lanes, pkgs = dispatch.parse_lanes(LANES), dispatch.parse_packages(PACKAGES)
    plan = dispatch.plan(pkgs, lanes)
    by = {a["package_id"]: a for a in plan.assignments}
    assert by["P1"]["route"] == ["a-h", "h-b"] and by["P1"]["priority"] == 1   # the 50 EUR package rides first
    assert plan.arrivals["P1"] < plan.arrivals["P2"]
    assert sorted(a["priority"] for a in plan.assignments) == [1, 2]


def test_capacity_queues_the_lower_priority_package():
    lanes, pkgs = dispatch.parse_lanes(LANES), dispatch.parse_packages(PACKAGES)
    hub = [l for l in lanes if l.id in ("a-h", "h-b")]
    profit, arrival = dispatch.simulate(pkgs, [hub, hub], [1, 2])
    assert arrival[0] < arrival[1]                       # one seat per trip: P2 waits for the next one
    _, swapped = dispatch.simulate(pkgs, [hub, hub], [2, 1])
    assert swapped[1] < swapped[0]


def test_unroutable_package_counts_as_missed():
    pkgs = dispatch.parse_packages(PACKAGES.replace("\tb\t-\t3\t900", "\tzz\t-\t3\t900"))
    plan = dispatch.plan(pkgs, dispatch.parse_lanes(LANES))
    assert plan.assignments[1]["route"] == [] and plan.arrivals["P2"] is None


def test_plan_dispatch_tool(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    wave = "# Dispatch Wave w1\n\nFollow /docs/dispatch.md.\n\nPackages: /ops/dispatch/w1/packages.tsv\nLanes: /ops/dispatch/w1/lanes.tsv\n"
    vm = FakeVM({"/ops/dispatch/w1/dispatch.md": wave, "/ops/dispatch/w1/packages.tsv": PACKAGES,
                 "/ops/dispatch/w1/lanes.tsv": LANES, "/docs/dispatch.md": "policy"})
    deps = TrialDeps(vm=vm, task_text="Plan the dispatch wave described in /ops/dispatch/w1/dispatch.md.")
    _, returned = run(deps, [[("plan_dispatch", {"wave_path": "/ops/dispatch/w1/dispatch.md"})], final("{}")])
    body = returned.split("EXACTLY this JSON object, nothing else:\n")[1].split("\n")[0]
    assert {a["package_id"] for a in json.loads(body)["assignments"]} == {"P1", "P2"}
    assert "/docs/dispatch.md" in returned and deps.checks[-1]["plan_dispatch"] == "/ops/dispatch/w1/dispatch.md"
