"""Purchase-request crosslist reports in code (pure; the tool in agent/tools/crosslist.py does the IO).

The workspace's crosslist policy (`/docs/purchase-request-crosslist.md`) fixes everything but the reading of the OCR:
the report columns, that a line matches only when every listed spec equals the catalogue product's property
(spec labels with spaces = property keys with underscores), the availability arithmetic, and the exact `reason`
strings. Columns and reasons are parsed from the policy text, so a workspace that words them differently still gets
its own. The model only says, per OCR line, which catalogue SKU the description names and which specs were listed.
"""

import re
from dataclasses import dataclass, field

DEFAULT_COLUMNS = ["line_no", "competitor_code", "requested_description", "requested_qty", "branch_id", "branch_open",
                   "match_status", "matched_sku", "matched_product_name", "available_today", "fulfillable_qty",
                   "short_qty", "reason"]
def reason_kind(reason: str) -> str | None:
    """Which case a policy reason string describes."""
    low = reason.lower()
    if "not exactly match" in low or "not match" in low or "mismatch" in low:
        return "mismatch"
    if "closed" in low:
        return "closed"
    if "insufficient" in low or "short" in low:
        return "short"
    if "available" in low:
        return "available"
    return None

DEFAULT_REASONS = {
    "mismatch": "requested properties do not exactly match catalogue product",
    "closed": "target branch is closed today",
    "available": "exact property match; requested quantity available today",
    "short": "exact property match; branch has insufficient same-day stock",
}


@dataclass
class Policy:
    columns: list[str] = field(default_factory=lambda: list(DEFAULT_COLUMNS))
    reasons: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_REASONS))
    exact_status: str = "exact"
    mismatch_status: str = "property_mismatch"


def parse_policy(text: str) -> Policy:
    pol = Policy()
    block = re.search(r"columns must be exactly:?\s*```[a-z]*\s*\n(.+?)\n\s*```", text, re.I | re.S)
    if block:
        cols = [c.strip().strip("`") for c in re.split(r"[,\t]", block.group(1)) if c.strip()]
        if cols:
            pol.columns = cols
    tail = text.split("`reason`", 1)[1] if "`reason`" in text else ""
    for r in re.findall(r"^\s*[-*]\s*`([^`]+)`", tail, re.M):
        kind = reason_kind(r)
        if kind:
            pol.reasons[kind] = r
    m = re.search(r"exact matches,? use `match_status` exactly `([^`]+)`", text, re.I)
    if m:
        pol.exact_status = m.group(1)
    m = re.search(r"`match_status` exactly `([^`]+)`,? leave", text, re.I)
    if m:
        pol.mismatch_status = m.group(1)
    return pol


def _norm_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    s = str(v).strip().lower()
    if s in ("yes", "true"):
        return "true"
    if s in ("no", "false"):
        return "false"
    try:
        f = float(s)
        return str(int(f)) if f == int(f) else str(f)
    except ValueError:
        return re.sub(r"\s+", " ", s)


def spec_key(label: str) -> str:
    return re.sub(r"[\s\-]+", "_", label.strip().lower())


def spec_mismatches(specs: dict[str, str], properties: dict) -> list[str]:
    """Listed specs the product does not have exactly (label 'intake l min' -> property 'intake_l_min')."""
    props = {k.lower(): v for k, v in (properties or {}).items()}
    out = []
    for label, value in specs.items():
        key = spec_key(label)
        if key not in props or _norm_value(props[key]) != _norm_value(value):
            out.append(f"{label}={value} (catalogue: {props.get(key, 'absent')})")
    return out


@dataclass
class Line:
    line_no: int
    competitor_code: str
    requested_qty: int
    description: str
    sku: str | None
    specs: dict[str, str]


@dataclass
class Branch:
    id: str
    open: bool
    stock: dict[str, int]          # sku -> max(on_hand - reserved, 0)


def row(line: Line, product: dict | None, branch: Branch, pol: Policy) -> tuple[dict, list[str]]:
    """One report row and the spec mismatches behind it."""
    name = (product or {}).get("name") or (product or {}).get("product_name") or ""
    mism = spec_mismatches(line.specs, (product or {}).get("properties", {})) if product else ["no catalogue product"]
    r = {"line_no": line.line_no, "competitor_code": line.competitor_code,
         "requested_description": name or line.description, "requested_qty": line.requested_qty,
         "branch_id": branch.id, "branch_open": "true" if branch.open else "false"}
    if mism:
        r.update(match_status=pol.mismatch_status, matched_sku="", matched_product_name="", available_today=0,
                 fulfillable_qty=0, short_qty=line.requested_qty, reason=pol.reasons["mismatch"])
        return r, mism
    available = branch.stock.get(line.sku or "", 0)
    fulfillable = min(line.requested_qty, available) if branch.open else 0
    reason = (pol.reasons["closed"] if not branch.open else
              pol.reasons["available"] if fulfillable >= line.requested_qty else pol.reasons["short"])
    r.update(match_status=pol.exact_status, matched_sku=line.sku, matched_product_name=name,
             available_today=available, fulfillable_qty=fulfillable, short_qty=line.requested_qty - fulfillable,
             reason=reason)
    return r, []


def render(rows: list[dict], pol: Policy) -> str:
    lines = ["\t".join(pol.columns)]
    lines += ["\t".join(str(r.get(c, "")) for c in pol.columns) for r in rows]
    return "\n".join(lines) + "\n"
