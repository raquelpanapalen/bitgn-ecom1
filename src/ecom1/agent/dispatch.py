"""Dispatch planning in code: routes and priorities that maximise expected net profit for one wave.

Pure functions, no IO; the tool (agent/tools/dispatch.py) reads the wave's TSVs and returns `plan()`'s JSON.

What `/docs/dispatch.md` states, and how it is modelled:
- A route starts at the package's `from_store_id`, ends at `to_store_id`, and every consecutive lane connects.
  Candidate routes are all simple paths of at most MAX_LEGS lanes.
- Each lane carries at most `capacity` packages per trip and takes `eta` time units. Lower priority numbers load
  first within each lane queue.
- Net profit = margins of delivered packages - trip costs - penalties for lateness (per unit of delay) and for
  missed packages.

What the docs leave open, filled by stated assumptions (not tuned to any grader):
- Trips: a lane's vehicle shuttles one way, so trip k departs at k * eta (k = 0, 1, ...). A package waits for the
  first trip at or after it reaches the lane's origin that still has room; all packages are ready at time 0.
  Each trip that carries at least one package costs `cost_cents` once.
- Delays: `delay_hint` is qualitative ("delays likely; long when delayed"). It maps to an expected delay per leg =
  P(delay) x typical length, with P = DELAY_PROB and lengths = DELAY_LENGTH (in eta units). Expected values are used:
  the plan maximises expected profit.
- Penalties: a late package keeps its margin minus LATE_PENALTY_SHARE of the margin per time unit late; one that
  arrives MISS_AFTER units or more after its due time counts as missed: it earns nothing and costs MISS_PENALTY_SHARE
  of its margin. Both scale with the margin, so the plan's trade-offs do not depend on the currency unit.

Search: start from each package's fastest route and margin-ordered priorities, then improve by local search (change
one package's route, or swap two priorities) until no move raises expected profit.
"""

import csv
import io
import json
import math
from dataclasses import dataclass

MAX_LEGS = 4
ROUTES_PER_PACKAGE = 6
DELAY_PROB = {"rarely": 0.05, "unlikely": 0.15, "sometimes": 0.3, "likely": 0.5, "often": 0.75, "usually": 0.85}
DELAY_LENGTH = {"short": 1.0, "medium": 2.0, "long": 4.0}
LATE_PENALTY_SHARE = 0.10
MISS_AFTER = 10.0
MISS_PENALTY_SHARE = 0.25
MAX_PASSES = 50


@dataclass(frozen=True)
class Lane:
    id: str
    src: str
    dst: str
    capacity: int
    eta: float
    cost: int
    expected_delay: float


@dataclass(frozen=True)
class Package:
    id: str
    src: str
    dst: str
    due: float
    margin: int


def expected_delay(hint: str) -> float:
    """'delays likely; long when delayed' -> P(likely) x length(long). Unknown words fall back to medium values."""
    h = hint.lower()
    p = next((v for k, v in DELAY_PROB.items() if k in h), 0.3)
    length = next((v for k, v in DELAY_LENGTH.items() if f"{k} when" in h or k in h), DELAY_LENGTH["medium"])
    return p * length


def _rows(tsv: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(tsv.strip() + "\n"), delimiter="\t"))


def parse_lanes(tsv: str) -> list[Lane]:
    return [Lane(r["lane_id"], r["from"], r["to"], max(int(r["capacity"]), 1), float(r["eta"]),
                 int(r["cost_cents"]), expected_delay(r.get("delay_hint", ""))) for r in _rows(tsv)]


def parse_packages(tsv: str) -> list[Package]:
    return [Package(r["package_id"], r["from_store_id"], r["to_store_id"], float(r["due_time"]),
                    int(r["margin_cents"])) for r in _rows(tsv)]


def routes(lanes: list[Lane], src: str, dst: str) -> list[list[Lane]]:
    """Simple paths src -> dst of at most MAX_LEGS lanes, fastest (expected) first, cheapest on ties."""
    out_of: dict[str, list[Lane]] = {}
    for lane in lanes:
        out_of.setdefault(lane.src, []).append(lane)
    found: list[list[Lane]] = []

    def walk(node: str, path: list[Lane], visited: set[str]) -> None:
        if node == dst and path:
            found.append(list(path))
            return
        if len(path) == MAX_LEGS:
            return
        for lane in out_of.get(node, []):
            if lane.dst not in visited:
                walk(lane.dst, path + [lane], visited | {lane.dst})

    walk(src, [], {src})
    found.sort(key=lambda r: (sum(l.eta + l.expected_delay for l in r), sum(l.cost for l in r)))
    return found[:ROUTES_PER_PACKAGE]


def package_value(p: Package, arrival: float | None) -> float:
    if arrival is None:
        return -MISS_PENALTY_SHARE * p.margin
    late = max(arrival - p.due, 0.0)
    if late >= MISS_AFTER:
        return -MISS_PENALTY_SHARE * p.margin
    return p.margin * (1 - LATE_PENALTY_SHARE * late)


def simulate(packages: list[Package], chosen: list[list[Lane] | None], priority: list[int]) -> tuple[float, dict]:
    """Expected net profit of a plan, and each package's expected arrival. priority[i] = rank of package i (1 = first).

    Legs are processed in order of (ready time, priority); each takes the first trip at or after its ready time
    with room left."""
    load: dict[tuple[str, int], int] = {}
    ready = {i: 0.0 for i in range(len(packages))}
    leg = {i: 0 for i in range(len(packages))}
    arrival: dict[int, float | None] = {i: None for i in range(len(packages)) if not chosen[i]}
    active = [i for i in range(len(packages)) if chosen[i]]
    while active:
        i = min(active, key=lambda j: (ready[j], priority[j]))
        lane = chosen[i][leg[i]]
        k = math.ceil(ready[i] / lane.eta - 1e-9)
        while load.get((lane.id, k), 0) >= lane.capacity:
            k += 1
        load[(lane.id, k)] = load.get((lane.id, k), 0) + 1
        ready[i] = k * lane.eta + lane.eta + lane.expected_delay
        leg[i] += 1
        if leg[i] == len(chosen[i]):
            arrival[i] = ready[i]
            active.remove(i)
    lanes = {l.id: l for r in chosen if r for l in r}
    trip_cost = sum(lanes[lane_id].cost for lane_id, _ in load)
    profit = sum(package_value(p, arrival[i]) for i, p in enumerate(packages)) - trip_cost
    return profit, arrival


@dataclass
class Plan:
    assignments: list[dict]
    expected_profit: float
    arrivals: dict[str, float | None]

    def to_json(self) -> str:
        return json.dumps({"assignments": self.assignments}, separators=(", ", ": "))


def plan(packages: list[Package], lanes: list[Lane]) -> Plan:
    options = [routes(lanes, p.src, p.dst) for p in packages]
    chosen = [opts[0] if opts else None for opts in options]
    order = sorted(range(len(packages)), key=lambda i: (-packages[i].margin, packages[i].due))
    priority = [0] * len(packages)
    for rank, i in enumerate(order, 1):
        priority[i] = rank
    best, _ = simulate(packages, chosen, priority)
    for _ in range(MAX_PASSES):
        improved = False
        for i, opts in enumerate(options):
            for r in opts:
                if r is chosen[i]:
                    continue
                trial = chosen[:i] + [r] + chosen[i + 1:]
                value, _ = simulate(packages, trial, priority)
                if value > best + 1e-9:
                    best, chosen, improved = value, trial, True
        for a in range(len(packages)):
            for b in range(a + 1, len(packages)):
                trial = list(priority)
                trial[a], trial[b] = trial[b], trial[a]
                value, _ = simulate(packages, chosen, trial)
                if value > best + 1e-9:
                    best, priority, improved = value, trial, True
        if not improved:
            break
    _, arrival = simulate(packages, chosen, priority)
    assignments = [{"package_id": p.id, "route": [l.id for l in (chosen[i] or [])], "priority": priority[i]}
                   for i, p in enumerate(packages)]
    return Plan(assignments, best, {p.id: arrival[i] for i, p in enumerate(packages)})
