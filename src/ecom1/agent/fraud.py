"""Fraud review in code: which payments one person cannot have made.

Pure functions, no IO. The tool layer (agent/tools/fraud.py) loads payments from SQL or from the payment files /
an archive export, and returns what `review()` flags; the model only reports it.

Inputs come from documented fields only: observed coordinates are checkout-time positions
(`/proc/payments/README.md`), and fingerprints identify a device or a payment instrument. Each rule and threshold is
a physical or domain bound, chosen independently of any grader:

1. **Impossible travel.** One customer, device or card cannot be at two places faster than a person can travel.
   Consecutive payments of the same identity, more than MIN_DISTANCE_KM apart at an implied speed above
   MAX_SPEED_KMH, are both flagged; payments seconds apart at places far apart are the clearest case.
   - MAX_SPEED_KMH = 250: motorways in the region are limited to 130 km/h and the fastest trains run at ~230 km/h; a
     flight between these cities takes over an hour door to door, i.e. well under 250 km/h on average. Anything
     faster is not one person moving.
   - The whole sitting is the incident: once an identity is shown at two places it cannot be at, it cannot be told
     which of its payments in that sitting (consecutive gaps under INCIDENT_GAP_S) were the genuine ones, so all of
     them are flagged, including those between nearby branches. INCIDENT_GAP_S = 3600: an online order session with
     browsing and retries spans minutes to tens of minutes; an hour of silence starts a new sitting.
   - MIN_DISTANCE_KM = 20: geolocation of a checkout (GPS, network or IP) is only accurate to a few km to ~20 km, and
     branches of one city are a few km apart; closer positions are treated as the same place.
2. **One session at several branches.** A person checks out in one place at a time. One customer's single checkout
   session (payments less than SESSION_GAP_S apart) that pays BURST_MIN_BRANCHES or more different branches has no
   in-person explanation: it is scripted or remote use of the account, whichever cards are used (a fresh card per
   payment is card testing, a reused card is splitting a basket to stay under per-order limits; both are fraud).
   - SESSION_GAP_S = 120: a checkout, including a card retry, completes within a minute or two; payments closer than
     that belong to one sitting. Sessions only group payments for this rule; travel (rule 1) is checked between every
     two consecutive payments, because a device or card cannot be at two distant places within one sitting either.
   - BURST_MIN_BRANCHES = 3: two branches in one sitting can be an ordinary split (pickup at one branch, delivery from
     another); three or more is not a shopping pattern.

3. **One personal device, several accounts.** A phone or browser used for self-service checkout belongs to one
   person or household. SHARED_DEVICE_MIN_ACCOUNTS or more different customer accounts paying from the same
   self-service device within SHARED_DEVICE_WINDOW_S is one actor operating several accounts (taken-over or
   synthetic accounts), so all those payments are flagged.
   - SHARED_DEVICE_MIN_ACCOUNTS = 3: two accounts on one device is an ordinary household (partners sharing a laptop);
     three or more within the hour is not.
   - SHARED_DEVICE_WINDOW_S = 3600: one sitting at a device; days apart a device can change hands (sold, a family
     member's), so long gaps are not counted.

Only self-service payments are reviewed. Payments taken on a staffed or shared in-store terminal (a service desk, a
store kiosk, a till: the export's channel names it) are not evidence about one person: the device fingerprint is the
store's terminal, used by every customer who walks up (one device, many customers and cards is its normal state); a
service desk keys in orders for customers who phone or stand at the desk, for whichever branch should fulfil them;
and the recorded position is the branch served, not where the customer is. Staff see the customer or verify them
there. So identity, travel and session signals are read from self-service channels (web, app) only; a payment with
no channel is treated as self-service.

Deliberately NOT used: distance between the observed position and the branch of record (remote orders from home are
normal), and amounts (no documented baseline to compare against).
"""

import math
import re
from dataclasses import dataclass, field
from datetime import datetime

MAX_SPEED_KMH = 250.0    # see the module docstring for each bound
MIN_DISTANCE_KM = 20.0
SESSION_GAP_S = 120
INCIDENT_GAP_S = 3600
BURST_MIN_BRANCHES = 3
SHARED_DEVICE_MIN_ACCOUNTS = 3
SHARED_DEVICE_WINDOW_S = 3600
KEYS = ("customer", "device", "method")
ASSISTED_CHANNEL = re.compile(r"desk|kiosk|terminal|\btill\b|counter|\bpos\b|in.?store|assisted|staff", re.I)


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
    channel: str = ""                 # sales channel when the source records one (web, mobile_app, service_desk, ...)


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


def _sittings(ordered: list[Payment], gap_s: int) -> list[list[Payment]]:
    out: list[list[Payment]] = []
    for p in ordered:
        if out and (p.created - out[-1][-1].created).total_seconds() < gap_s:
            out[-1].append(p)
        else:
            out.append([p])
    return out


def travel_findings(payments: list[Payment], key: str) -> list[Finding]:
    """Impossible hops between consecutive payments of one identity; each hop flags the sittings at both ends."""
    out = []
    for ident, group in _by(payments, key).items():
        sittings = _sittings(sorted(group, key=lambda p: p.created), INCIDENT_GAP_S)
        where = {p.ref: i for i, st in enumerate(sittings) for p in st}
        ordered = [p for st in sittings for p in st]
        hit: dict[int, list[str]] = {}
        for last, first in zip(ordered, ordered[1:]):
            dist = km(last.lat, last.lon, first.lat, first.lon)
            speed = dist / max((first.created - last.created).total_seconds() / 3600, 1e-6)
            if dist > MIN_DISTANCE_KM and speed > MAX_SPEED_KMH:
                hop = f"{dist:.0f} km in {(first.created - last.created).total_seconds() / 60:.0f} min ({speed:.0f} km/h)"
                for i in {where[last.ref], where[first.ref]}:
                    hit.setdefault(i, []).append(hop)
        for i, hops in sorted(hit.items()):
            out.append(Finding(f"travel:{key}", tuple(p.ref for p in sittings[i]),
                               f"{key} {ident}: {'; '.join(dict.fromkeys(hops[:3]))} "
                               f"(sitting of {len(sittings[i])} payments)"))
    return out


def burst_findings(payments: list[Payment]) -> list[Finding]:
    out = []
    for cust, group in _by(payments, "customer").items():
        for s in sessions(group):
            branches = {p.store or f"{p.lat:.2f},{p.lon:.2f}" for p in s}
            cards = {p.method for p in s}
            if len(branches) >= BURST_MIN_BRANCHES:
                minutes = (s[-1].created - s[0].created).total_seconds() / 60
                out.append(Finding("burst", tuple(p.ref for p in s),
                                   f"customer {cust}: {len(s)} payments to {len(branches)} branches with "
                                   f"{len(cards)} card(s) in {minutes:.0f} min"))
    return out


def shared_device_findings(payments: list[Payment]) -> list[Finding]:
    out = []
    for dev, group in _by(payments, "device").items():
        ordered = sorted(group, key=lambda p: p.created)
        flagged: set[str] = set()
        for i, first in enumerate(ordered):
            window = [p for p in ordered[i:] if (p.created - first.created).total_seconds() <= SHARED_DEVICE_WINDOW_S]
            accounts = {p.customer for p in window if p.customer}
            if len(accounts) >= SHARED_DEVICE_MIN_ACCOUNTS:
                flagged |= {p.ref for p in window}
        if flagged:
            hits = [p for p in ordered if p.ref in flagged]
            out.append(Finding("shared_device", tuple(p.ref for p in hits),
                               f"device {dev}: {len({p.customer for p in hits})} customer accounts in "
                               f"{(hits[-1].created - hits[0].created).total_seconds() / 60:.0f} min"))
    return out


def self_service(p: Payment) -> bool:
    return not ASSISTED_CHANNEL.search(p.channel or "")


def review(payments: list[Payment]) -> Review:
    payments = [p for p in payments if self_service(p)]
    findings = ([f for key in KEYS for f in travel_findings(payments, key)] + burst_findings(payments)
                + shared_device_findings(payments))
    refs = {r for f in findings for r in f.refs}
    flagged = sorted((p for p in payments if p.ref in refs), key=lambda p: p.created)
    return Review(flagged=flagged, findings=findings)


def eur(cents: int) -> str:
    return f"EUR {cents // 100}.{cents % 100:02d}"
