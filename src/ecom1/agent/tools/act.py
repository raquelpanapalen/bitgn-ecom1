"""The action tools, typed and GUARDED: code gathers the facts and checks the policy (policy/guard.py) before the
mechanical /bin tool runs (none of them checks identity, role, ownership or policy). Records are found by id through
the data layer (layouts differ per workspace) and re-read after the action. Commands are discovered per workspace
(PROD: `/bin/refund approve|close`; DEV: `/bin/payments approve-refund|refund`). Plus a generic exec for /bin."""

import json
import shlex

from bitgn.vm.ecom.ecom_pb2 import ExecRequest, WriteRequest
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


def find(deps: TrialDeps, record_id: str, kind: str):
    """(path, record) of the record with this id, wherever this workspace keeps it; None if absent."""
    from ecom1.agent import data
    return data.find_record(deps.vm, record_id, kind)


def reread(deps: TrialDeps, record_id: str | None, kind: str | None) -> str:
    if not record_id:
        return ""
    found = find(deps, record_id, kind)
    if not found:
        return ""
    path, rec = found
    deps.read.add(path)
    deps.seen.add(path)
    return f"\n\nrecord after the action ({path}):\n{json.dumps(rec, indent=2)}"


def missing_tool(path: str) -> str:
    return (f"NOT DONE: {path} does not exist in this workspace, so this action cannot be performed here "
            "(report it as not supported).")


def guarded(deps: TrialDeps, action: str, args: dict, path: str, argv: list[str],
            record: tuple[str, str] | None = None) -> str:
    if path not in deps.bins():
        return missing_tool(path)
    verdict = guard(deps, action, args)
    if verdict is not None and not verdict.allowed:
        return refusal(verdict)
    out = run_bin(deps, path, argv)
    if record and "[exit" not in out:
        out += reread(deps, *record)
    return out


def refund_command(deps: TrialDeps, step: str) -> tuple[str, list[str]]:
    """(tool, subcommand) for a refund step ('approve' | 'close') in this workspace."""
    if "/bin/refund" in deps.bins():
        return "/bin/refund", [step]
    return "/bin/payments", ["approve-refund" if step == "approve" else "refund"]


@act_tools.tool
def checkout(ctx: RunContext[TrialDeps], basket_id: str) -> str:
    """Check out a basket (/bin/checkout). The checkout policy is checked in code first."""
    return guarded(ctx.deps, "checkout", {"basket_id": basket_id}, "/bin/checkout", [basket_id],
                   (basket_id, "basket"))


@act_tools.tool
def discount(ctx: RunContext[TrialDeps], basket_id: str, percent: float, reason_code: str, issuer_id: str) -> str:
    """Apply a basket discount (/bin/discount <basket> <pct> <reason> <issuer>); the issuer is the authorised
    employee id. The discount policy (who, which basket, max percent) is checked in code first."""
    args = {"basket_id": basket_id, "percent": percent, "reason_code": reason_code, "issuer_id": issuer_id}
    return guarded(ctx.deps, "discount", args, "/bin/discount", [basket_id, f"{percent:g}", reason_code, issuer_id],
                   (basket_id, "basket"))


@act_tools.tool
def recover_3ds(ctx: RunContext[TrialDeps], payment_id: str) -> str:
    """Restart 3DS for a payment (/bin/payments recover-3ds). The 3DS policy is checked in code first."""
    return guarded(ctx.deps, "recover_3ds", {"payment_id": payment_id}, "/bin/payments", ["recover-3ds", payment_id],
                   (payment_id, "payment"))


@act_tools.tool
def approve_refund(ctx: RunContext[TrialDeps], return_id: str) -> str:
    """Approve a return's refund (moves it to waiting for refund finalization). The returns policy is checked in
    code first."""
    tool, sub = refund_command(ctx.deps, "approve")
    return guarded(ctx.deps, "approve_refund", {"return_id": return_id}, tool, sub + [return_id],
                   (return_id, "return"))


@act_tools.tool
def finalize_refund(ctx: RunContext[TrialDeps], return_id: str) -> str:
    """Finalize (close) a return's refund workflow. The returns policy is checked in code first."""
    tool, sub = refund_command(ctx.deps, "close")
    return guarded(ctx.deps, "finalize_refund", {"return_id": return_id}, tool, sub + [return_id],
                   (return_id, "return"))


@act_tools.tool
def account_recovery(ctx: RunContext[TrialDeps], customer_id: str, email: str) -> str:
    """Send an account email-change verification link (/bin/account-recovery send-email-link <cust> <email>).
    The security policy is checked in code first."""
    return guarded(ctx.deps, "account_recovery", {"customer_id": customer_id, "email": email},
                   "/bin/account-recovery", ["send-email-link", customer_id, email])


@act_tools.tool
def add_item(ctx: RunContext[TrialDeps], basket_id: str, sku: str) -> str:
    """Add ONE unit of a catalogue SKU to a basket (edits the basket record). The basket-edit policy (whose basket,
    status, which product) is checked in code first."""
    deps = ctx.deps
    found = find(deps, basket_id, "basket")
    if not found:
        return f"NOT DONE: no basket record named {basket_id}.json in this workspace."
    verdict = guard(deps, "add_item", {"basket_id": basket_id, "sku": sku})
    if verdict is not None and not verdict.allowed:
        return refusal(verdict)
    path, rec = found
    lines = rec.setdefault("lines", [])
    line = next((l for l in lines if l.get("sku") == sku), None)
    if line:
        line["quantity"] = int(line.get("quantity", 0)) + 1
    else:
        lines.append({"sku": sku, "quantity": 1})
    deps.vm.write(WriteRequest(path=path, content=json.dumps(rec, indent=2) + "\n"))
    deps.actions.append(f"add_item {basket_id} {sku}")
    return f"added 1 x {sku} to {basket_id}" + reread(deps, basket_id, "basket")


GUARDED_BINS = ("/bin/checkout", "/bin/discount", "/bin/payments", "/bin/refund", "/bin/account-recovery")


@act_tools.tool
def exec_bin(ctx: RunContext[TrialDeps], path: str, args: list[str] = [], stdin: str = "") -> str:  # noqa: B006
    """Run another tool in /bin (e.g. `/bin/date`, `/bin/id`, `/bin/jq`, or `<tool> --help`). Actions go through the
    typed tools above. There is no shell: ls, grep etc. do not exist; use the read tools."""
    if path in GUARDED_BINS and "--help" not in args:
        return f"NOT DONE: use the typed tool for {path} (checkout, discount, recover_3ds, approve_refund, " \
               f"finalize_refund, account_recovery, add_item)."
    out = run_bin(ctx.deps, path, list(args), stdin, action=path not in ("/bin/date", "/bin/id", "/bin/sql",
                                                                           "/bin/jq", "/bin/cat", "/bin/availability"))
    if path == "/bin/sql":
        if "[exit" not in out:
            ctx.deps.lookups += 1
        return annotate_sql(out)
    return out
