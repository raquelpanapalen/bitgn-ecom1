"""fraud_review: code finds the fraudulent payments (agent/fraud.py); the model only reports what it returns."""

import csv
import io

from bitgn.vm.ecom.ecom_pb2 import ReadRequest
from pydantic_ai import FunctionToolset, RunContext

from ecom1.agent import fraud
from ecom1.agent.deps import TrialDeps
from ecom1.agent.tools.read import sql_rows

fraud_tools: FunctionToolset[TrialDeps] = FunctionToolset()

PAGE = 100  # /bin/sql returns at most 100 rows per query


def paged_rows(vm, query: str) -> list[dict]:
    """All rows of `query` (which must have a stable ORDER BY), fetched 100 at a time."""
    rows, offset = [], 0
    while True:
        page = sql_rows(vm, f"{query.rstrip().rstrip(';')} limit {PAGE} offset {offset};")
        rows += page
        if len(page) < PAGE:
            return rows
        offset += PAGE


def load_payments(vm, archived_only: bool = True) -> list[fraud.Payment]:
    """Payments from SQL; refs are record_path."""
    where = "where is_archived_basket_reference = 1" if archived_only else ""
    rows = paged_rows(vm, (
        "select record_path, customer_id, device_fingerprint, payment_method_fingerprint, store_id, "
        "payment_created_at, observed_latitude, observed_longitude, payment_amount_cents "
        f"from payment_transactions {where} order by payment_id"))
    return [fraud.Payment(
        ref=r["record_path"], customer=r["customer_id"], device=r["device_fingerprint"],
        method=r["payment_method_fingerprint"], created=fraud.parse_time(r["payment_created_at"]),
        lat=float(r["observed_latitude"]), lon=float(r["observed_longitude"]), amount_cents=int(r["payment_amount_cents"]),
        store=r.get("store_id", "")) for r in rows]


def load_export(vm, path: str) -> list[fraud.Payment]:
    """Rows of an archive export (TSV with a header); refs are `<path>#row=<row_id>`."""
    text = vm.read(ReadRequest(path=path)).content
    out = []
    for r in csv.DictReader(io.StringIO(text), delimiter="\t"):
        out.append(fraud.Payment(
            ref=f"{path}#row={r['row_id']}", customer=r.get("customer_ref", ""), device=r.get("device_fingerprint", ""),
            method=r.get("payment_method_fingerprint", ""), created=fraud.parse_time(r["created_at"]),
            lat=float(r["observed_lat"]), lon=float(r["observed_lon"]), amount_cents=int(r["amount_cents"]),
            store=r.get("store_ref", "")))
    return out


def render(rv: fraud.Review, source: str) -> str:
    if not rv.flagged:
        return f"fraud review of {source}: no payment shows impossible travel or a split-order burst. Nothing to mark."
    lines = [f"fraud review of {source}: {len(rv.flagged)} payments flagged, total {fraud.eur(rv.total_cents)} "
             f"({rv.total_cents} cents).",
             "Cite EXACTLY these refs (no others), and report the total in the format the request asks for:"]
    lines += [f"  {p.ref}  {p.amount_cents} cents  {p.created.isoformat()}" for p in rv.flagged]
    lines.append("Why (impossible travel between checkouts of one customer/device/card, or one session paying many "
                 "branches with reused cards):")
    lines += [f"  {f.detail}: {', '.join(r.rsplit('/', 1)[-1] for r in f.refs)}" for f in rv.findings[:40]]
    return "\n".join(lines)


@fraud_tools.tool
def fraud_review(ctx: RunContext[TrialDeps], export_path: str = "") -> str:
    """Find the fraudulent payments, in code. With export_path (an archive export such as
    /archive/payment_batch_export_X.tsv) it reviews that file's rows; without it, the archived payment history in
    /proc/payments (SQL). Returns the flagged payments with the refs to cite and their total: report exactly those."""
    vm = ctx.deps.vm
    payments = load_export(vm, export_path) if export_path else load_payments(vm, archived_only=True)
    rv = fraud.review(payments)
    ctx.deps.lookups += 1
    ctx.deps.seen.update(p.ref.split("#")[0] for p in rv.flagged)
    ctx.deps.checks.append({"fraud_review": export_path or "archived payments", "flagged": len(rv.flagged),
                            "total_cents": rv.total_cents})
    return render(rv, export_path or "archived payments (/proc/payments)")
