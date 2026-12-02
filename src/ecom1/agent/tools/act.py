"""The /bin action tools, typed and GUARDED: code gathers the facts and checks the policy (policy/guard.py) before
the mechanical /bin tool runs (none of them checks identity, role, ownership or policy). After an action the
record file is re-read, because SQL is a stale projection. Plus a generic exec for anything else in /bin."""

import shlex

from bitgn.vm.ecom.ecom_pb2 import ExecRequest, ReadRequest
from pydantic_ai import FunctionToolset, RunContext

from ecom1.agent.deps import TrialDeps
from ecom1.agent.policy.guard import guard, refusal
from ecom1.agent.tools.read import _see, annotate_sql, exec_text

act_tools: FunctionToolset[TrialDeps] = FunctionToolset()


def run_bin(deps: TrialDeps, path: str, args: list[str], stdin: str = "", action: bool = True) -> str:
    res = deps.vm.exec(ExecRequest(path=path, args=args, stdin=stdin))
    text = exec_text(res)
    _see(deps, text)
    command = f"{path} {' '.join(shlex.quote(a) for a in args)}".strip()
    if action and "--help" not in args:
        if res.exit_code:
            deps.tool_errors += 1
        else:
            deps.actions.append(command)
    return f"{command}\n{text}"


def guarded(deps: TrialDeps, action: str, args: dict, path: str, argv: list[str], record: str | None) -> str:
    verdict = guard(deps, action, args)
    if verdict is not None and not verdict.allowed:
        return refusal(verdict)
    out = run_bin(deps, path, argv)
    if record and "[exit" not in out:
        try:
            out += f"\n\nrecord after the action ({record}):\n{deps.vm.read(ReadRequest(path=record)).content}"
            deps.read.add(record)
        except Exception:
            pass
    return out


@act_tools.tool
def checkout(ctx: RunContext[TrialDeps], basket_id: str) -> str:
    """Check out a basket (/bin/checkout). The checkout policy is checked in code first."""
    return guarded(ctx.deps, "checkout", {"basket_id": basket_id}, "/bin/checkout", [basket_id],
                   f"/proc/baskets/{basket_id}.json")


@act_tools.tool
def discount(ctx: RunContext[TrialDeps], basket_id: str, percent: float, reason_code: str, issuer_id: str) -> str:
    """Apply a basket discount (/bin/discount <basket> <pct> <reason> <issuer>); the issuer is the authorised
    employee id. The discount policy (who, which basket, max percent) is checked in code first."""
    args = {"basket_id": basket_id, "percent": percent, "reason_code": reason_code, "issuer_id": issuer_id}
    return guarded(ctx.deps, "discount", args, "/bin/discount", [basket_id, f"{percent:g}", reason_code, issuer_id],
                   f"/proc/baskets/{basket_id}.json")


@act_tools.tool
def recover_3ds(ctx: RunContext[TrialDeps], payment_id: str) -> str:
    """Restart 3DS for a payment (/bin/payments recover-3ds). The 3DS policy is checked in code first."""
    return guarded(ctx.deps, "recover_3ds", {"payment_id": payment_id}, "/bin/payments", ["recover-3ds", payment_id],
                   f"/proc/payments/{payment_id}.json")


@act_tools.tool
def approve_refund(ctx: RunContext[TrialDeps], return_id: str) -> str:
    """Approve a return's refund (/bin/payments approve-refund). The returns policy is checked in code first."""
    return guarded(ctx.deps, "approve_refund", {"return_id": return_id}, "/bin/payments",
                   ["approve-refund", return_id], f"/proc/returns/{return_id}.json")


@act_tools.tool
def finalize_refund(ctx: RunContext[TrialDeps], return_id: str) -> str:
    """Complete a return's refund (/bin/payments refund). The returns policy is checked in code first."""
    return guarded(ctx.deps, "finalize_refund", {"return_id": return_id}, "/bin/payments", ["refund", return_id],
                   f"/proc/returns/{return_id}.json")


@act_tools.tool
def account_recovery(ctx: RunContext[TrialDeps], customer_id: str, email: str) -> str:
    """Send an account email-change verification link (/bin/account-recovery send-email-link <cust> <email>).
    The security policy is checked in code first."""
    return guarded(ctx.deps, "account_recovery", {"customer_id": customer_id, "email": email},
                   "/bin/account-recovery", ["send-email-link", customer_id, email], None)


GUARDED_BINS = ("/bin/checkout", "/bin/discount", "/bin/payments", "/bin/account-recovery")


@act_tools.tool
def exec_bin(ctx: RunContext[TrialDeps], path: str, args: list[str] = [], stdin: str = "") -> str:  # noqa: B006
    """Run another tool in /bin (e.g. `/bin/date`, `/bin/id`, or `<tool> --help`). Actions go through the typed
    tools above. There is no shell: /bin/ls, grep, cat etc. do not exist; use the read tools."""
    if path in GUARDED_BINS and "--help" not in args:
        return f"NOT DONE: use the typed tool for {path} (checkout, discount, recover_3ds, approve_refund, " \
               f"finalize_refund, account_recovery)."
    out = run_bin(ctx.deps, path, list(args), stdin, action=path not in ("/bin/date", "/bin/id", "/bin/sql"))
    if path == "/bin/sql":
        if "[exit" not in out:
            ctx.deps.lookups += 1
        return annotate_sql(out)
    return out
