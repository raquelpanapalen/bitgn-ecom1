"""build_crosslist: the purchase-request crosslist TSV, built in code (agent/crosslist.py) from the workspace policy.
The model reads the OCR and says which catalogue SKU each line names and which specs were listed; code checks the
specs, the branch and the stock, and writes the file."""

from bitgn.vm.ecom.ecom_pb2 import ReadRequest, WriteRequest
from pydantic import BaseModel, Field
from pydantic_ai import FunctionToolset, RunContext

from ecom1.agent import crosslist
from ecom1.agent.deps import TrialDeps, norm
from ecom1.agent.tools.act import file_refusal, requested_write_path

crosslist_tools: FunctionToolset[TrialDeps] = FunctionToolset()
POLICY_NAME = "purchase-request-crosslist.md"


class CrosslistLine(BaseModel):
    line_no: int
    competitor_code: str
    requested_qty: int
    description: str = Field(description="the requested item as written in the OCR")
    sku: str | None = Field(None, description="the catalogue SKU the description names (even if a spec conflicts); "
                                              "None if no catalogue product fits the description")
    specs: dict[str, str] = Field(default_factory=dict, description="every listed spec, label -> value, as written")


def _policy(deps: TrialDeps) -> tuple[str | None, crosslist.Policy]:
    """(path, parsed policy) of the workspace's crosslist policy, wherever /docs keeps it."""
    from ecom1.agent import data
    paths = data.find_paths(deps.vm, POLICY_NAME, root="/docs")
    if not paths:
        return None, crosslist.Policy()
    return paths[0], crosslist.parse_policy(deps.vm.read(ReadRequest(path=paths[0])).content)


def _branch(deps: TrialDeps, branch: str):
    """(path, record) of the store given by id or by name (e.g. 'PowerTools Salzburg Nord')."""
    from ecom1.agent import data
    found = data.find_record(deps.vm, branch, "store")
    if found:
        return found
    want = " ".join(branch.lower().split())
    for path, rec in data.records(deps.vm, deps.layout(), "store"):
        name = " ".join(str(data.field(rec, "name", "")).lower().split())
        if name == want or (want and want in name) or (name and name in want):
            return path, rec
    return None


@crosslist_tools.tool
def build_crosslist(ctx: RunContext[TrialDeps], export_path: str, branch: str, lines: list[CrosslistLine]) -> str:
    """Write the purchase-request crosslist TSV the request asks for, following the workspace crosslist policy (columns,
    exact spec matching, availability, reasons are all applied in code). Give the export path from the request, the
    target PowerTools branch named in the OCR (id or name), and one entry per OCR line with the catalogue SKU the
    description names and every listed spec as written."""
    from ecom1.agent import data
    deps = ctx.deps
    export_path = requested_write_path(deps, export_path)
    if refused := file_refusal(deps, export_path, under_named=False):
        return refused
    policy_path, pol = _policy(deps)
    found = _branch(deps, branch)
    if not found:
        return f"NOT DONE: no store record matches branch {branch!r}; give its id or exact name."
    store_path, store = found
    stock = {i.get("sku"): max(int(i.get("on_hand", 0)) - int(i.get("reserved", 0)), 0)
             for i in (data.field(store, "inventory") or [])}
    target = crosslist.Branch(id=str(data.field(store, "id", "")), open=bool(data.field(store, "is_open", False)),
                              stock=stock)
    rows, notes, cited = [], [], [store_path] + ([policy_path] if policy_path else [])
    for ln in sorted(lines, key=lambda x: x.line_no):
        product = data.find_record(deps.vm, ln.sku, "product") if ln.sku else None
        if product:
            cited.append(product[0])
            deps.skus_checked.add(ln.sku)
        r, mismatches = crosslist.row(crosslist.Line(ln.line_no, ln.competitor_code, ln.requested_qty, ln.description,
                                                     ln.sku if product else None, ln.specs),
                                      product[1] if product else None, target, pol)
        rows.append(r)
        if mismatches:
            notes.append(f"line {ln.line_no}: {r['match_status']}: {'; '.join(mismatches)}")
    content = crosslist.render(rows, pol)
    path = norm(export_path)
    deps.vm.write(WriteRequest(path=path, content=content))
    deps.actions.append(f"build_crosslist {path}")
    deps.read.update(cited)
    return (f"wrote {path}:\n{content}\n" + ("\n".join(notes) + "\n" if notes else "")
            + "Cite: " + ", ".join(dict.fromkeys(cited)) + " (and the uploaded OCR file).")
