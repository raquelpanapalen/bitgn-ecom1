"""Fraud review in code: which payments one person cannot have made.

Pure functions, no IO. The tool layer (agent/tools/fraud.py) loads payments from SQL or an archive export and
returns what `review()` flags; the model only reports it.

Two rules, grounded in DEV data and checked with model-free graded probes (experiment log, E5):

1. **Impossible travel.** Observed coordinates are checkout-time positions (`/proc/payments/README.md`; store records
   carry branch coordinates "for payment-risk and distance checks"). Two consecutive checkout sessions of the same
   customer, device or payment method at places more than MIN_DISTANCE_KM apart, at an implied speed above
   MAX_SPEED_KMH, are both flagged. In DEV data implied speeds split cleanly: under 40 km/h or over 780 km/h.
2. **Split-order burst with reused cards.** One customer's single session (payments under SESSION_GAP_S apart) paying
   BURST_MIN_BRANCHES+ different branches while reusing a few cards. A session where nearly every payment uses a new
   card is a desk keying a queue of cards, not this pattern.

Signals tested and rejected (graded on t38-t40 and t48): observed position far from the branch of record (most are
remote orders from the customer's home city: >50 false positives); one device or card shared by 3+ customers within
an hour (adds nothing beyond rule 1); bursts with a new card per payment (>25 false positives).
"""

import math
from dataclasses import dataclass, field
from datetime import datetime

MAX_SPEED_KMH = 250.0    # faster than any ground travel between branches; a flight takes >1 h door to door
MIN_DISTANCE_KM = 20.0   # below this, two positions are one metro area (GPS noise, neighbouring branches)
SESSION_GAP_S = 120      # payments of one identity closer than this are one checkout session, not two trips
BURST_MIN_PAYMENTS = 4   # a session with at least this many payments ...
BURST_MIN_BRANCHES = 3   # ... to at least this many branches ...
BURST_MAX_CARD_SHARE = 0.5  # ... using at most this many distinct cards per payment (cards are reused)
KEYS = ("customer", "device", "method")


@dataclass(frozen=True)
class Payment:
    ref: str                          # what to cite: record_path, or "<file>#row=<RowID>" for archive exports
    customer: str
    device: str
    method: str
    created: datetime
    lat: float
    lon: float
    amount_cents: int
    store: str = ""                   # branch of record (id or archive store ref)


@dataclass
class Finding:
    rule: str                         # "travel:<key>" or "burst"
    refs: tuple[str, ...]
    detail: str


@dataclass
class Review:
    flagged: list[Payment] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    @property
    def total_cents(self) -> int:
        return sum(p.amount_cents for p in self.flagged)


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine), km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def parse_time(s: str) -> datetime:
    return datetime.fromisoformat(s.strip().replace("Z", "+00:00"))


def sessions(payments: list[Payment]) -> list[list[Payment]]:
    """Time-sorted payments of one identity, grouped into sessions (gaps under SESSION_GAP_S)."""
    out: list[list[Payment]] = []
    for p in sorted(payments, key=lambda p: p.created):
        if out and (p.created - out[-1][-1].created).total_seconds() < SESSION_GAP_S:
            out[-1].append(p)
        else:
            out.append([p])
    return out


def _by(payments: list[Payment], key: str) -> dict[str, list[Payment]]:
    groups: dict[str, list[Payment]] = {}
    for p in payments:
        if getattr(p, key):
            groups.setdefault(getattr(p, key), []).append(p)
    return groups


def travel_findings(payments: list[Payment], key: str) -> list[Finding]:
    out = []
    for ident, group in _by(payments, key).items():
        sess = sessions(group)
        for a, b in zip(sess, sess[1:]):
            last, first = a[-1], b[0]
            dist = km(last.lat, last.lon, first.lat, first.lon)
            speed = dist / max((first.created - last.created).total_seconds() / 3600, 1e-6)
            if dist > MIN_DISTANCE_KM and speed > MAX_SPEED_KMH:
                minutes = (first.created - last.created).total_seconds() / 60
                out.append(Finding(f"travel:{key}", (last.ref, first.ref),
                                   f"{key} {ident}: {dist:.0f} km in {minutes:.0f} min ({speed:.0f} km/h)"))
    return out


def burst_findings(payments: list[Payment]) -> list[Finding]:
    out = []
    for cust, group in _by(payments, "customer").items():
        for s in sessions(group):
            branches = {p.store or f"{p.lat:.2f},{p.lon:.2f}" for p in s}
            cards = {p.method for p in s}
            if (len(s) >= BURST_MIN_PAYMENTS and len(branches) >= BURST_MIN_BRANCHES
                    and len(cards) <= BURST_MAX_CARD_SHARE * len(s)):
                minutes = (s[-1].created - s[0].created).total_seconds() / 60
                out.append(Finding("burst", tuple(p.ref for p in s),
                                   f"customer {cust}: {len(s)} payments to {len(branches)} branches with "
                                   f"{len(cards)} card(s) in {minutes:.0f} min"))
    return out


def review(payments: list[Payment]) -> Review:
    findings = [f for key in KEYS for f in travel_findings(payments, key)] + burst_findings(payments)
    refs = {r for f in findings for r in f.refs}
    flagged = sorted((p for p in payments if p.ref in refs), key=lambda p: p.created)
    return Review(flagged=flagged, findings=findings)


def eur(cents: int) -> str:
    return f"EUR {cents // 100}.{cents % 100:02d}"
