"""Per-trial state shared by tools, hooks and validators."""

import re
from dataclasses import dataclass, field

from bitgn.vm.ecom.ecom_connect import EcomRuntimeClientSync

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
    lookups: int = 0                                  # record reads/searches and successful SQL queries
    tool_errors: int = 0                              # runtime failures (ConnectError, failing action tools)
    actions: list[str] = field(default_factory=list)  # action tool calls that succeeded
    base_effort: int = 1                              # index into settings.EFFORTS where replies start
    effort: int = 1                                   # current index (raised after a capped reply)
    warned: bool = False
    err_internal_rejects: int = 0
    gated: set[str] = field(default_factory=set)      # answer checks already sent back once
    stat_cache: dict[str, str] = field(default_factory=dict)
    checks: list = field(default_factory=list)        # answer checks that ran, for the record
    verdicts: list = field(default_factory=list)      # (action, args, guard.Verdict) for every guarded action

    @property
    def is_staff(self) -> bool:
        return self.identity.startswith("emp_") or "employee" in self.roles


def norm(path: str) -> str | None:
    """`/`-rooted path, or None for strings that are not paths (labels, tool names with arguments)."""
    r = path.strip().strip("`'\"")
    base = r.split("#")[0]
    if not r or " " in base or (":" in base and not base.startswith("/")):
        return None
    return r if r.startswith("/") else "/" + r


def parse_identity(id_output: str) -> tuple[str, list[str]]:
    user = re.search(r"^user:\s*(\S+)", id_output, re.M)
    roles = re.search(r"^roles:\s*(.+)$", id_output, re.M)
    return (user.group(1) if user else "",
            [r.strip().lower() for r in roles.group(1).split(",")] if roles else [])
