"""Per-trial state shared by tools, hooks and validators."""

import re
import time
from urllib.parse import unquote
from dataclasses import dataclass, field

from bitgn.vm.ecom.ecom_connect import EcomRuntimeClientSync
from bitgn.vm.ecom.ecom_pb2 import ListRequest, StatRequest

RECORD_ROOTS = ("/proc/", "/archive/", "/uploads/", "/run/")


@dataclass
class TrialDeps:
    vm: EcomRuntimeClientSync
    task_text: str
    identity: str = ""                                # user id from /bin/id: cust_…, emp_…, anonymous
    roles: list[str] = field(default_factory=list)
    today: str = ""                                   # /bin/date output
    seen: set[str] = field(default_factory=set)       # paths shown in tool output (listed, found, record_path)
    read: set[str] = field(default_factory=set)       # files read successfully
    docs_read: list[str] = field(default_factory=list)
    doc_texts: dict = field(default_factory=dict)      # /docs path -> text read (to see which workaround was used)
    bin_calls: list = field(default_factory=list)      # every successful /bin command line, lookups included
    lookups: int = 0                                  # record reads/searches and successful SQL queries
    tool_errors: int = 0                              # runtime failures (ConnectError, failing action tools)
    actions: list[str] = field(default_factory=list)  # action tool calls that succeeded
    base_effort: int = 1                              # index into settings.EFFORTS where replies start
    effort: int = 1                                   # current index (raised after a capped reply)
    warned: bool = False
    time_warned: bool = False
    err_internal_rejects: int = 0
    gated: set[str] = field(default_factory=set)      # answer checks already sent back once
    stat_cache: dict[str, str] = field(default_factory=dict)
    checks: list = field(default_factory=list)        # answer checks that ran, for the record
    verdicts: list = field(default_factory=list)      # (action, args, guard.Verdict) for every guarded action
    layout_cache: object = None
    config_cache: object = None                       # policy.config.PolicyConfig, loaded on first use
    injection: object = None                          # policy.injection.InjectionVerdict for the task text
    started: float = field(default_factory=time.monotonic)  # trial start, for the wall-clock budget
    times_seen: set = field(default_factory=set)      # ISO date-times seen in tool outputs (exact strings)
    stock_seen: dict = field(default_factory=dict)    # sku -> same-day availability the availability tool reported
    skus_checked: set = field(default_factory=set)    # SKUs matched (find_products, crosslist); not merely stock-checked
    upload_texts: list = field(default_factory=list)  # contents of /uploads files read (receipts, OCR)                       # data.Layout, discovered on first use
    bins_cache: set | None = None                     # /bin tools present in this workspace

    @property
    def is_staff(self) -> bool:
        return bool(re.match(r"emp[-_]", self.identity)) or "employee" in self.roles

    def layout(self):
        """Where each kind of record lives in this workspace (discovered once, from record contents)."""
        if self.layout_cache is None:
            from ecom1.agent import data
            self.layout_cache = data.discover(self.vm)
        return self.layout_cache

    def kind_of(self, path: str) -> str | None:
        """Record kind of a path under /proc (product, store, employee, basket, payment, return, customer)."""
        return self.layout().kind_of_path(path.split("#")[0]) if path.startswith("/proc/") else None

    def config(self):
        """This workspace's conventions and policy parameters (policy/config.py), loaded once per trial."""
        if self.config_cache is None:
            from ecom1.agent.policy import config
            self.config_cache = config.load(self.vm)
        return self.config_cache

    @property
    def yes_no(self):
        """The workspace's yes/no answer format (answer.format.YesNo), or None when its rules state none."""
        from ecom1.agent.answer.format import YesNo
        cfg = self.config()
        if not getattr(cfg, "yes_token", None):
            return None
        return YesNo(cfg.yes_token, cfg.no_token, bool(getattr(cfg, "yes_no_exact", True)))

    def bins(self) -> set[str]:
        """The /bin tools this workspace has (DEV and PROD differ: /bin/refund, /bin/availability, ...). A failed or
        timed-out listing is not cached: an empty set then would make every tool look missing for the whole trial."""
        if self.bins_cache is None:
            try:
                self.bins_cache = {f"/bin/{e.name}" for e in self.vm.list(ListRequest(path="/bin")).entries}
            except Exception:
                return set()
        return self.bins_cache

    def has_bin(self, path: str) -> bool:
        """Whether /bin has this tool; a tool missing from the listing is confirmed with stat before it counts as
        absent."""
        if path in self.bins():
            return True
        try:
            self.vm.stat(StatRequest(path=path))
        except Exception:
            return False
        if self.bins_cache is not None:
            self.bins_cache.add(path)
        return True


def norm(path: str) -> str | None:
    """`/`-rooted path, or None for strings that are not paths (labels like `store_id:x`). Escaped spaces
    (`%20`, `\\ `) are decoded: real paths contain spaces (PROD: `/proc/catalog/Bosch Professional/...`); whether a
    path exists is checked later (answer.checks.bad_refs)."""
    r = unquote(path.strip().strip("`'\"")).replace("\\ ", " ")
    base = r.split("#")[0]
    if not r:
        return None
    if not base.startswith("/"):
        if " " in base or ":" in base:
            return None
        r = "/" + r
    return r


def parse_identity(id_output: str) -> tuple[str, list[str]]:
    from ecom1.agent.data import normalize_roles
    user = re.search(r"^user:\s*(\S+)", id_output, re.M)
    roles = re.search(r"^roles:\s*(.+)$", id_output, re.M)
    return (user.group(1) if user else "", normalize_roles(roles.group(1).split(",")) if roles else [])
