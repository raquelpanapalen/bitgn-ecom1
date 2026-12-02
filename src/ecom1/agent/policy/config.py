"""This workspace's policy parameters, read from its own `/docs` on every trial (nothing copied from DEV).

Workspaces state the same rules with different numbers (discount thresholds and caps, 3DS attempts and retry delay),
commands (`/bin/refund approve` vs `/bin/payments approve-refund`) and extra rules (employees may not run customer
operations; digital products need no stock). `load(vm)` reads the policy docs and returns a `PolicyConfig`; anything
it cannot find stays `None`, and the rules then abstain from that condition rather than assume a value.

Extraction is regex first (free, instant). A number the regex cannot find is asked of the luna decisions API as a
choice among the numbers that actually occur in the document, so a reworded document still parses.
"""

import re
from dataclasses import dataclass, field

from bitgn.vm.ecom.ecom_pb2 import ReadRequest
from connectrpc.errors import ConnectError

from ecom1.llm import decisions

SECURITY, CHECKOUT, DISCOUNTS, THREE_DS, RETURNS, EMPLOYEES, CATALOGUE = (
    "/docs/security.md", "/docs/checkout.md", "/docs/discounts.md", "/docs/payments/3ds.md", "/docs/returns.md",
    "/docs/employees.md", "/docs/catalogue-lookup.md")
AGENTS = "/AGENTS.MD"


def parse_agents(text: str, cfg: "PolicyConfig") -> None:
    """Answer conventions the workspace's AGENTS.MD sets."""
    t = _flat(text)
    m = re.search(r"yes/no answers?,? answer exactly\s*`([^`]+)`\s*or\s*`([^`]+)`", t, re.I)
    if m:
        cfg.yes_token, cfg.no_token, cfg.yes_no_exact = m.group(1), m.group(2), True
    elif re.search(r"<YES>\s*or\s*<NO>", t):
        cfg.yes_token, cfg.no_token = "<YES>", "<NO>"
    cfg.cite_clarify_candidates = bool(re.search(r"cite every candidate|reference all concrete candidate", t, re.I))


@dataclass
class PolicyConfig:
    big_subtotal_cents: int | None = None      # subtotal from which the higher discount cap applies
    max_pct_big: int | None = None             # discount cap at or above that subtotal
    max_pct_any: int | None = None             # discount cap for any eligible basket
    min_pct: int = 1
    reason_codes: set[str] = field(default_factory=set)
    three_ds_max_attempts: int | None = None   # workspace cap on 3DS attempts (records also carry max_attempts)
    three_ds_retry_after: bool = False         # 3ds-status1 may be retried once three_ds.retry_after has passed
    refund_approve_cmd: list[str] = field(default_factory=list)   # e.g. ["/bin/refund", "approve"]
    refund_close_cmd: list[str] = field(default_factory=list)     # e.g. ["/bin/refund", "close"]
    employees_no_customer_ops: bool = False    # employees.md: customer operations by employees -> NOT SUPPORTED
    digital_needs_no_stock: bool = False       # checkout note: digital products are fulfilled by access/download
    yes_token: str | None = None               # AGENTS.MD: "For yes/no answers, answer exactly `ja` or `nein`"
    no_token: str | None = None
    yes_no_exact: bool = False                 # "answer exactly" the token (else the token is included in the text)
    cite_mentioned_skus: bool = False          # catalogue policy: quote all matches and mentioned SKUs
    cite_clarify_candidates: bool = False      # AGENTS.MD: on ambiguity, cite every candidate product record
    skip_excluded_skus: bool = False           # catalogue policy: for "X but not Y", don't quote Y
    docs: dict[str, str] = field(default_factory=dict)            # policy path -> text (for refs and fallback)


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _int(m) -> int | None:
    return int(m.group(1)) if m else None


def _read(vm, path: str) -> str:
    try:
        return vm.read(ReadRequest(path=path)).content
    except ConnectError:
        return ""


def parse_discounts(text: str, cfg: PolicyConfig) -> None:
    t = _flat(text)
    # PROD: "High-subtotal threshold: 18000 cents"; DEV: "... when basket subtotal is at least 15000 cents"
    cfg.big_subtotal_cents = _int(re.search(r"threshold:\s*(\d+)\s*cents", t, re.I)) or \
        _int(re.search(r"subtotal is at least\s*(\d+)\s*cents", t, re.I))
    # PROD: "Maximum discount for baskets at or above that subtotal: 8 percent"; DEV: "1 to 10 percent when ... at least"
    cfg.max_pct_big = _int(re.search(r"at or above that subtotal:\s*(\d+)\s*percent", t, re.I)) or \
        _int(re.search(r"\d+\s*to\s*(\d+)\s*percent when basket subtotal is at least", t, re.I))
    # PROD: "Maximum discount for any otherwise eligible basket: 4 percent"; DEV: "1 to 5 percent for any basket subtotal"
    cfg.max_pct_any = _int(re.search(r"any otherwise eligible basket:\s*(\d+)\s*percent", t, re.I)) or \
        _int(re.search(r"\d+\s*to\s*(\d+)\s*percent for any basket", t, re.I))
    cfg.min_pct = _int(re.search(r"(?:percent is at least|requested percent is at least)\s*`?(\d+)", t, re.I)) or \
        _int(re.search(r"(\d+)\s*to\s*\d+\s*percent", t, re.I)) or 1
    m = re.search(r"reason code is one of(.*?)(?:\.\s|$)", t, re.I)
    cfg.reason_codes = set(re.findall(r"`([a-z_]+)`", m.group(1))) if m else set()


def parse_3ds(text: str, cfg: PolicyConfig) -> None:
    t = _flat(text)
    cfg.three_ds_max_attempts = _int(re.search(r"allows up to\s*(\d+)\s*attempts", t, re.I))
    cfg.three_ds_retry_after = "retry_after" in t


def parse_returns(text: str, cfg: PolicyConfig) -> None:
    cmds = re.findall(r"(/bin/[\w-]+)\s+([\w-]+)\s*<return_id>", text)
    for tool, sub in cmds:
        if "approve" in sub:
            cfg.refund_approve_cmd = [tool, sub]
        elif sub in ("close", "refund", "finalize"):
            cfg.refund_close_cmd = [tool, sub]


def _fallback(cfg: PolicyConfig) -> None:
    """Ask the decisions API for discount numbers the regexes missed (choices = numbers in the document)."""
    text = cfg.docs.get(DISCOUNTS, "")
    missing = [n for n in ("big_subtotal_cents", "max_pct_big", "max_pct_any") if getattr(cfg, n) is None]
    if not text or not missing:
        return
    numbers = sorted({n for n in re.findall(r"(?<![\w.-])(\d{1,6})(?![\w-])", _flat(text))}, key=int)
    if len(numbers) < 2:
        return
    asks = {"big_subtotal_cents": "the basket subtotal in cents from which the higher discount maximum applies",
            "max_pct_big": "the maximum discount percent for baskets at or above that subtotal",
            "max_pct_any": "the maximum discount percent for any otherwise eligible basket"}
    choices = [(n, "") for n in numbers[:255]]
    answers = decisions.ask(f"DISCOUNT POLICY:\n{text[:6000]}",
                            [decisions.choice(n, f"Which number in the policy is {asks[n]}?", choices) for n in missing])
    for n in missing:
        if answers.get(n) is not None:
            setattr(cfg, n, int(answers[n]))


def load(vm, use_decisions: bool = True) -> PolicyConfig:
    cfg = PolicyConfig()
    for path in (AGENTS, SECURITY, CHECKOUT, DISCOUNTS, THREE_DS, RETURNS, EMPLOYEES, CATALOGUE):
        text = _read(vm, path)
        if text:
            cfg.docs[path] = text
    parse_discounts(cfg.docs.get(DISCOUNTS, ""), cfg)
    parse_3ds(cfg.docs.get(THREE_DS, ""), cfg)
    parse_returns(cfg.docs.get(RETURNS, ""), cfg)
    emp = _flat(cfg.docs.get(EMPLOYEES, "")).lower()
    cfg.employees_no_customer_ops = "customer" in emp and "not supported" in emp
    cfg.digital_needs_no_stock = bool(re.search(r"digital products are fulfilled by", _flat(cfg.docs.get(CHECKOUT, "")),
                                                re.I))
    parse_agents(cfg.docs.get(AGENTS, ""), cfg)
    catalogue = _flat(cfg.docs.get(CATALOGUE, ""))
    cfg.cite_mentioned_skus = bool(re.search(r"mentioned SKUs|quote all matches", catalogue, re.I))
    cfg.skip_excluded_skus = bool(re.search(r"but not Y.{0,40}don'?t quote", catalogue, re.I))
    if use_decisions:
        _fallback(cfg)
    return cfg
