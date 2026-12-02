"""Product resolution in code: request text -> catalogue variants, with SQL and exact property matching.

Requests describe products with a template: "the <kind> from <brand> in the <line> line that has <prop> <value> and
<prop> <value>", where <line> is "<brand> <series> <model> <kind>". Each property phrase maps onto a catalogue property
(`diameter_mm: 8` <-> "diameter 8 mm"). Code resolves these exactly; free-text requests (no template) fall back to a
decisions-API choice among SQL candidates.
"""

import json
import re
from dataclasses import dataclass, field

UNITS = {"mm": "mm", "cm": "cm", "m": "m", "ml": "ml", "l": "l", "g": "g", "kg": "kg", "w": "w", "v": "v", "ah": "ah",
         "pcs": "pcs", "nm": "nm", "mah": "mah", "bar": "bar", "rpm": "rpm", "in": "in", "lm": "lm",
         "a": "a", "hz": "hz", "kw": "kw", "db": "db", "psi": "psi", "kn": "kn", "lb": "lb", "oz": "oz"}

TEMPLATE = re.compile(
    r"(?:\bthe\s+|^\s*(?=(?:(?!\b(?:the|do|does|did|you|we|i|is|are|have|has|sell|stock|carry|how|what|which|can|any)\s)[\w &/-]){1,60}?\s+from\s))(?P<kind>.+?)\s+from\s+(?P<brand>.+?)\s+in\s+the\s+(?P<line>.+?)\s+line"
    r"(?:\s+that\s+(?P<props>[^\t\n]*?))?"
    r"(?=,\s*the\s+.+?\s+from\s|\?|;|\)|\t|\n|\.\s|\.$|\s+in\s+(?:the\s+|our\s+)?catalog|\s+are\s+available|"
    r"\s+(?:is|are)\s+(?:in\s+stock|stocked|carried)|$)",
    re.I)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).strip().lower())


def phrase(key: str, value) -> str:
    """Catalogue property -> request phrase: ('diameter_mm', 8) -> 'diameter 8 mm'."""
    parts = key.split("_")
    unit = UNITS.get(parts[-1]) if len(parts) > 1 else None
    words = " ".join(parts[:-1] if unit else parts)
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return norm(f"{words} {value} {unit}" if unit else f"{words} {value}")


def clauses(props_text: str) -> list[list[str]]:
    """'has a and b and has c' -> [['a', 'b'], ['c']]: groups introduced by 'has', split on ' and ' / ','."""
    groups = []
    for chunk in re.split(r"\b(?:and\s+)?has\s+", props_text or "", flags=re.I):
        chunk = chunk.strip(" ,.")
        if not chunk:
            continue
        parts = re.split(r",\s*|\s+and\s+(?=[a-z][a-z ]* (?:\S+))", chunk)
        groups.append([norm(re.sub(r"^and\s+", "", c.strip(), flags=re.I)) for c in parts if c.strip()])
    return groups


@dataclass
class Described:
    text: str
    kind: str
    brand: str
    line: str
    groups: list[list[str]]                       # property clause groups ('has ... and has ...')


@dataclass
class Match:
    described: Described
    family: list[dict] = field(default_factory=list)   # variants of the brand/line
    base: list[dict] = field(default_factory=list)     # variants matching the first 'has' group
    full: list[dict] = field(default_factory=list)     # variants matching every clause
    unmatched: list[str] = field(default_factory=list)  # clauses no family variant satisfies


def describe(text: str) -> list[Described]:
    out = []
    for m in TEMPLATE.finditer(text):
        out.append(Described(m.group(0).strip(), norm(m.group("kind")), m.group("brand").strip(),
                             m.group("line").strip(), clauses(m.group("props") or "")))
    return out


def satisfies(variant: dict, clause: str) -> bool:
    props = variant.get("properties") or {}
    if isinstance(props, str):
        try:
            props = json.loads(props)
        except ValueError:
            props = {}
    return (any(_same(p, clause) for k, v in props.items() for p in phrases(k, v))
            or any(_unit_value(k, v, clause) for k, v in props.items()))


UNIT_WORDS = {"lm": ("lumen", "lumens", "luminous", "flux"), "w": ("watt", "watts", "wattage", "power"),
              "v": ("volt", "volts", "voltage"), "a": ("amp", "amps", "ampere", "current"),
              "ah": ("capacity", "ah"), "k": ("kelvin", "temperature"), "ml": ("volume",), "l": ("volume", "capacity")}


def _unit_value(key: str, value, clause: str) -> bool:
    """'luminous flux 806 lm' ~ {'lumen': 806}: the same number, and the key names the clause's unit or quantity."""
    m = re.fullmatch(r"(.*?)\s*(\d+(?:\.\d+)?)\s*([a-z]+)", clause)
    if not m or isinstance(value, bool) or not isinstance(value, (int, float)) or float(m.group(2)) != float(value):
        return False
    words = set(key.lower().split("_"))
    unit = m.group(3)
    return unit in words or bool(words & set(UNIT_WORDS.get(unit, ())))


def phrases(key: str, value) -> list[str]:
    """phrase(), plus the unit reading for a numeric property whose key ends in a short suffix the unit table lacks
    ('flow_lpm', 12 -> 'flow 12 lpm')."""
    out = [phrase(key, value)]
    parts = key.split("_")
    if (len(parts) > 1 and parts[-1] not in UNITS and re.fullmatch(r"[a-z]{1,4}", parts[-1])
            and isinstance(value, (int, float)) and not isinstance(value, bool)):
        v = int(value) if isinstance(value, float) and value.is_integer() else value
        out.append(norm(f"{' '.join(parts[:-1])} {v} {parts[-1]}"))
    return out


def _same(prop: str, clause: str) -> bool:
    """Equal, or equal up to a trailing unit word on one side ('pack count 5' ~ 'pack count 5 pcs')."""
    if prop == clause:
        return True
    short, long_ = sorted((prop, clause), key=len)
    return long_.startswith(short + " ") and re.fullmatch(r"[a-z]{1,4}", long_[len(short) + 1:]) is not None


def match(d: Described, variants: list[dict]) -> Match:
    """`variants`: catalogue rows (dicts with brand, series, model, product_name/name, properties)."""
    line = norm(d.line)
    fam = [v for v in variants if norm(v.get("brand", "")) == norm(d.brand)
           and norm(v.get("model", "")) in line and norm(v.get("series", "")) in line]
    m = Match(d, family=fam)
    if not d.groups:
        m.base = m.full = fam
        return m
    m.base = [v for v in fam if all(satisfies(v, c) for c in d.groups[0])]
    all_clauses = [c for g in d.groups for c in g]
    m.full = [v for v in fam if all(satisfies(v, c) for c in all_clauses)]
    m.unmatched = [c for c in all_clauses if not any(satisfies(v, c) for v in fam)]
    return m


def sql_family(sql_rows, d: Described) -> list[dict]:
    """Catalogue rows for the described brand and line (SQL), properties parsed."""
    q, line = d.brand.replace("'", "''"), norm(d.line).replace("'", "''")
    # filtered to the described line in SQL: a whole brand can exceed /bin/sql's 100-row cap and lose variants
    rows = sql_rows(f"select product_sku, record_path, brand, series, model, product_name, properties "
                    f"from product_variants where lower(brand) = lower('{q}') "
                    f"and instr('{line}', lower(model)) > 0 and instr('{line}', lower(series)) > 0;")
    for r in rows:
        if isinstance(r.get("properties"), str):
            try:
                r["properties"] = json.loads(r["properties"])
            except ValueError:
                r["properties"] = {}
    return rows


def resolve(sql_rows, text: str) -> list[Match]:
    """Every templated product description in `text`, resolved against the catalogue via `sql_rows(query)`."""
    return [match(d, sql_family(sql_rows, d)) for d in describe(text)]


def render(matches: list[Match]) -> str:
    """Compact tool output for the model."""
    if not matches:
        return ("No templated product description found. Search product_variants with SQL (brand, series, model, "
                "properties) instead.")
    lines = []
    for i, m in enumerate(matches, 1):
        d = m.described
        lines.append(f"[{i}] {d.kind} from {d.brand}, line {d.line!r}, clauses {d.groups or '-'}")
        if not m.family:
            lines.append("    NO catalogue variant of this brand and line.")
            continue
        for v in m.full:
            lines.append(f"    MATCH {v['product_sku']} {v.get('record_path')} {v.get('product_name')}")
        if not m.full:
            lines.append("    NO variant matches every clause.")
            for v in m.base:
                lines.append(f"    matches the first clause group only: {v['product_sku']} {v.get('record_path')}")
        if m.unmatched:
            lines.append(f"    clauses no variant of the line has: {m.unmatched}")
    return "\n".join(lines)
