"""fraud_review: code finds the fraudulent payments (agent/fraud.py); the model only reports what it returns."""

import csv
import io

from bitgn.vm.ecom.ecom_pb2 import ReadRequest
from pydantic_ai import FunctionToolset, RunContext

from ecom1.agent import fraud
from ecom1.agent.deps import TrialDeps

fraud_tools: FunctionToolset[TrialDeps] = FunctionToolset()

def to_payment(path: str, rec: dict) -> fraud.Payment | None:
    from ecom1.agent import data
    try:
        return fraud.Payment(
            ref=path, customer=data.field(rec, "customer_id", ""), device=data.field(rec, "device_fingerprint", ""),
            method=data.field(rec, "payment_method_fingerprint", ""),
            created=fraud.parse_time(data.field(rec, "created_at")),
            lat=float(data.field(rec, "observed_lat")), lon=float(data.field(rec, "observed_lon")),
            amount_cents=int(data.field(rec, "amount_cents")), store=data.field(rec, "store_id", "") or "",
            channel=str(rec.get("channel") or rec.get("sales_channel") or ""))
    except (TypeError, ValueError):
        return None  # a payment without a time, position or amount cannot be reviewed


def load_payments(deps: TrialDeps, archived_only: bool = True) -> list[fraud.Payment]:
    """Payment records from files, wherever this workspace keeps them (data layer; no SQL). When records carry an
    archived flag and archived_only is set, only archived ones; when none carries the flag, all of them."""
    from ecom1.agent import data
    recs = data.records(deps.vm, deps.layout(), "payment")
    if archived_only and any(data.field(r, "archived") is not None for _, r in recs):
        recs = [(p, r) for p, r in recs if data.field(r, "archived")]
    return [x for x in (to_payment(p, r) for p, r in recs) if x is not None]


def load_export(vm, path: str) -> list[fraud.Payment]:
    """Rows of an archive export (TSV with a header); refs are `<path>#row=<row_id>`."""
    text = vm.read(ReadRequest(path=path)).content
    out = []
    for r in csv.DictReader(io.StringIO(text), delimiter="\t"):
        out.append(fraud.Payment(
            ref=f"{path}#row={r['row_id']}", customer=r.get("customer_ref", ""), device=r.get("device_fingerprint", ""),
            method=r.get("payment_method_fingerprint", ""), created=fraud.parse_time(r["created_at"]),
            lat=float(r["observed_lat"]), lon=float(r["observed_lon"]), amount_cents=int(r["amount_cents"]),
            store=r.get("store_ref", ""), channel=r.get("archive_channel") or r.get("channel") or ""))
    return out


def render(rv: fraud.Review, source: str) -> str:
    if not rv.flagged:
        return f"fraud review of {source}: no payment shows impossible travel or a split-order burst. Nothing to mark."
    lines = [f"fraud review of {source}: {len(rv.flagged)} payments flagged, total {fraud.eur(rv.total_cents)} "
             f"({rv.total_cents} cents).",
             "Cite EXACTLY these refs (no others), and report the total in the format the request asks for:"]
    lines += [f"  {p.ref}  {p.amount_cents} cents  {p.created.isoformat()}" for p in rv.flagged]
    lines.append("Why (impossible travel between checkouts of one customer/device/card, one checkout session "
                 "paying 3+ branches, or one personal device paying for 3+ accounts within the hour; staffed/shared in-store terminals such as service desks and kiosks are not "
                 "evidence about one person and are not reviewed):")
    lines += [f"  {f.detail}: {', '.join(r.rsplit('/', 1)[-1] for r in f.refs)}" for f in rv.findings[:40]]
    return "\n".join(lines)


@fraud_tools.tool
def fraud_review(ctx: RunContext[TrialDeps], export_path: str = "") -> str:
    """Find the fraudulent payments, in code. With export_path (an archive export such as
    /archive/payment_batch_export_X.tsv) it reviews that file's rows; without it, the archived payment history in
    the workspace's payment records. Returns the flagged payments with the refs to cite and their total: report exactly those."""
    vm = ctx.deps.vm
    if export_path:
        payments, loaded_from = load_export(vm, export_path), "export"
    else:
        payments, loaded_from = load_payments(ctx.deps), "payment records"
    rv = fraud.review(payments)
    ctx.deps.lookups += 1
    ctx.deps.seen.update(p.ref.split("#")[0] for p in rv.flagged)
    ctx.deps.checks.append({"fraud_review": export_path or "archived payments", "loaded_from": loaded_from,
                            "payments": len(payments), "flagged": len(rv.flagged),
                            "total_cents": rv.total_cents})
    return render(rv, export_path or "archived payment records")
