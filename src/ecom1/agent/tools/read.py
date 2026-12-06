"""Read-only tools on the live runtime (ECOM state is SQL plus /proc files; no in-memory copy)."""

import json
import re
from typing import Literal

from bitgn.vm.ecom.ecom_pb2 import (
    ExecRequest, FindRequest, ListRequest, NodeKind, ReadRequest, SearchRequest, StatRequest, TreeRequest,
)
from pydantic_ai import FunctionToolset, RunContext

from ecom1.agent.deps import RECORD_ROOTS, TrialDeps, norm
from ecom1.agent.settings import SHOW_MATCHES

read_tools: FunctionToolset[TrialDeps] = FunctionToolset()

PATHS_IN_TEXT = re.compile(r"(/(?:proc|docs|archive|uploads|run)/[A-Za-z0-9_./+@-]+)")
SQL_TRUNCATED = re.compile(r"result truncated at (\d+) rows", re.I)


ISO_SEEN = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})")


def _see(deps: TrialDeps, text: str) -> None:
    deps.seen.update(p.rstrip(".,;:") for p in PATHS_IN_TEXT.findall(text or ""))
    deps.times_seen.update(ISO_SEEN.findall(text or ""))


def _tree_lines(entry, prefix: str = "", is_last: bool = True) -> list[str]:
    lines = [f"{prefix}{'`-- ' if is_last else '|-- '}{entry.name}"]
    child_prefix = f"{prefix}{'    ' if is_last else '|   '}"
    kids = list(entry.children)
    for i, child in enumerate(kids):
        lines.extend(_tree_lines(child, child_prefix, i == len(kids) - 1))
    return lines


def render_tree(vm, root: str = "/", level: int = 2) -> str:
    res = vm.tree(TreeRequest(root=root, level=level))
    kids = list(res.root.children)
    body = "\n".join([res.root.name or root] + [l for i, c in enumerate(kids) for l in _tree_lines(c, "", i == len(kids) - 1)])
    if getattr(res, "truncated", False):
        body += "\n[TRUNCATED: use a narrower root]"
    return f"tree -L {level} {root}\n{body}"


def exec_text(res) -> str:
    parts = [res.stdout.rstrip()] if res.stdout else []
    if res.stderr:
        parts.append(f"stderr:\n{res.stderr.rstrip()}")
    if res.exit_code:
        parts.append(f"[exit {res.exit_code}]")
    return "\n".join(parts) or "."


@read_tools.tool
def tree(ctx: RunContext[TrialDeps], root: str = "/", level: int = 2) -> str:
    """Show the folder tree under root; level 0 = unlimited depth."""
    return render_tree(ctx.deps.vm, root, level)


@read_tools.tool
def list_dir(ctx: RunContext[TrialDeps], path: str = "/") -> str:
    """List the entries of one folder (folders end with /). Listings are complete."""
    res = ctx.deps.vm.list(ListRequest(path=path))
    names = [f"{e.name}/" if e.kind == NodeKind.NODE_KIND_DIR else e.name for e in res.entries]
    ctx.deps.seen.update(f"{path.rstrip('/')}/{n}" for n in names if not n.endswith("/"))
    return f"ls {path}\n" + ("\n".join(names) or ".")


@read_tools.tool
def read(ctx: RunContext[TrialDeps], path: str, start_line: int = 0, end_line: int = 0) -> str:
    """Read a file, optionally a 1-based inclusive line range (0 = from start / to end)."""
    res = ctx.deps.vm.read(ReadRequest(path=path, start_line=start_line, end_line=end_line))
    p = norm(path) or path
    ctx.deps.read.add(p)
    ctx.deps.seen.add(p)
    if p.startswith("/docs/") and p not in ctx.deps.docs_read:
        ctx.deps.docs_read.append(p)
    if p.startswith("/docs/"):
        ctx.deps.doc_texts[p] = ctx.deps.doc_texts.get(p, "") + "\n" + res.content
    if p.startswith(RECORD_ROOTS):
        ctx.deps.lookups += 1
    if p.startswith("/uploads/"):
        ctx.deps.upload_texts.append(res.content)
    _see(ctx.deps, res.content)
    body = res.content
    if getattr(res, "truncated", False):
        body += "\n[TRUNCATED: read a smaller line range with start_line/end_line]"
    return f"cat {path}\n{body}"


@read_tools.tool
def find(ctx: RunContext[TrialDeps], name: str, root: str = "/",
         kind: Literal["all", "files", "dirs"] = "all") -> str:
    """Find files or folders by EXACT file name (case-insensitive), e.g. `basket_014.json` or `README.md`."""
    k = {"all": NodeKind.NODE_KIND_UNSPECIFIED, "files": NodeKind.NODE_KIND_FILE, "dirs": NodeKind.NODE_KIND_DIR}[kind]
    res = ctx.deps.vm.find(FindRequest(root=root, name=name, kind=k, limit=0))
    paths = list(res.paths) if hasattr(res, "paths") else []
    ctx.deps.seen.update(paths)
    if root.startswith(RECORD_ROOTS):
        ctx.deps.lookups += 1
    return f"find {root} -iname {name!r}\n" + _shown(paths, "paths")


def _shown(items: list[str], what: str) -> str:
    if len(items) <= SHOW_MATCHES:
        return "\n".join(items) if items else f"(no {what})"
    return "\n".join(items[:SHOW_MATCHES]) + (
        f"\n[{len(items)} {what} in total, showing the first {SHOW_MATCHES}: narrow the pattern or root, or use sql]")


@read_tools.tool
def search(ctx: RunContext[TrialDeps], pattern: str, root: str = "/") -> str:
    """Case-insensitive regex search over file contents under root; returns path:line:text."""
    res = ctx.deps.vm.search(SearchRequest(root=root, pattern=pattern, limit=0))
    hits = [f"{m.path}:{m.line}:{m.line_text}" for m in res.matches]
    ctx.deps.times_seen.update(t for m in res.matches for t in ISO_SEEN.findall(m.line_text))
    ctx.deps.seen.update(m.path for m in res.matches)
    if root.startswith(RECORD_ROOTS) or any(m.path.startswith(RECORD_ROOTS) for m in res.matches):
        ctx.deps.lookups += 1
    return f"rg -n {pattern!r} {root}\n" + _shown(hits, "matching lines")


@read_tools.tool
def stat(ctx: RunContext[TrialDeps], path: str) -> str:
    """Whether a path exists, and whether it is a file or a folder."""
    res = ctx.deps.vm.stat(StatRequest(path=path))
    return f"{path}: {'folder' if res.kind == NodeKind.NODE_KIND_DIR else 'file'}"


def annotate_sql(text: str) -> str:
    m = SQL_TRUNCATED.search(text or "")
    if m:
        text += (f"\n[NOTE: only the first {m.group(1)} rows were returned; the result is INCOMPLETE. Use count(*)/"
                 f"sum() aggregates, a narrower WHERE, or LIMIT/OFFSET paging before relying on it.]")
    return text


@read_tools.tool
def sql(ctx: RunContext[TrialDeps], query: str) -> str:
    """Run a read-only SQLite query over the catalogue/runtime projection (/bin/sql). Discover tables with
    `select name, sql from sqlite_schema where sql is not null`. Select `record_path` to get the file to cite.
    The projection is a snapshot from the start of the session: after an action, read the record file instead."""
    res = ctx.deps.vm.exec(ExecRequest(path="/bin/sql", stdin=query))
    text = exec_text(res)
    if not res.exit_code:
        ctx.deps.lookups += 1
        ctx.deps.bin_calls.append("/bin/sql")
        _see(ctx.deps, text)
    return annotate_sql(f"/bin/sql <<'SQL'\n{query.strip()}\nSQL\n{text}")


def sql_rows(vm, query: str) -> list[dict]:
    """Rows of a query as dicts (/bin/sql --json); a trailing truncation warning line is ignored."""
    res = vm.exec(ExecRequest(path="/bin/sql", args=["--json"], stdin=query))
    if res.exit_code:
        raise ValueError(f"sql failed: {(res.stderr or res.stdout).strip()[:300]}")
    text = "\n".join(l for l in (res.stdout or "").splitlines() if not SQL_TRUNCATED.search(l)).strip()
    rows = json.loads(text) if text else []
    return rows if isinstance(rows, list) else []


def product_family_from_files(deps: TrialDeps, brand: str) -> list[dict]:
    """A brand's product records, shaped like catalog.sql_family rows (no SQL)."""
    from ecom1.agent import data
    rows = []
    for path, rec in data.records(deps.vm, deps.layout(), "product"):
        if str(data.field(rec, "brand", "")).lower() != brand.lower():
            continue
        rows.append({"product_sku": data.field(rec, "sku"), "record_path": path, "brand": data.field(rec, "brand"),
                     "series": rec.get("series", ""), "model": rec.get("model", ""),
                     "product_name": data.field(rec, "name", ""), "properties": rec.get("properties") or {}})
    return rows


@read_tools.tool
def find_products(ctx: RunContext[TrialDeps], text: str) -> str:
    """Resolve product descriptions written as "the <kind> from <brand> in the <line> line that has ..." (paste the
    request text or the rows) to exact catalogue variants, in code. MATCH lines are the exact products, with the
    record_path to cite. For counts and availability answers, cite only MATCH products that you counted / that are
    available; "matches the first clause group only" and unmatched clauses mean the described product does not exist."""
    from ecom1.agent import catalog
    try:
        matches = catalog.resolve(lambda q: sql_rows(ctx.deps.vm, q), text)
    except Exception:  # SQL down or failing (PROD): the same resolution from the product records
        matches = [catalog.match(d, product_family_from_files(ctx.deps, d.brand)) for d in catalog.describe(text)]
    ctx.deps.lookups += 1
    out = catalog.render(matches)
    ctx.deps.skus_checked.update(re.findall(r"^\s*MATCH (\S+)", out, re.M))
    _see(ctx.deps, out)
    return out


def _store_record(deps: TrialDeps, store: str):
    """(path, record) for a store given its record path or its id."""
    from ecom1.agent import data
    if store.startswith("/"):
        rec = data.read_json(deps.vm, store)
        return (store, rec) if rec else None
    return data.find_record(deps.vm, store, "store")


def _sql_stock(deps: TrialDeps, store_id: str, skus: list[str]) -> dict[str, int] | None:
    """Same-day availability from the SQL projection (store_inventory), or None when SQL cannot give it."""
    if not skus or not re.fullmatch(r"[\w.-]+", store_id) or not all(re.fullmatch(r"[\w.-]+", s) for s in skus):
        return None
    listed = ",".join(f"'{s}'" for s in skus)
    for col in ("available_today_quantity", "max(on_hand - reserved, 0)"):
        try:
            rows = sql_rows(deps.vm, f"select product_sku, {col} as available from store_inventory "
                                     f"where store_id='{store_id}' and product_sku in ({listed})")
        except Exception:
            continue
        return {str(r["product_sku"]): max(int(r.get("available") or 0), 0) for r in rows}
    return None


def _availability_text(head: str, skus: list[str], stock: dict[str, int], at_least: int) -> str:
    rows = "\n".join(f"{s}\t{stock.get(s, 0)}" for s in skus)
    out = f"{head}\nsku\tavailable\n{rows}"
    if at_least:
        ok = [s for s in skus if stock.get(s, 0) >= at_least]
        low = [s for s in skus if s not in ok]
        out += (f"\n{len(ok)} of {len(skus)} have at least {at_least} available: {', '.join(ok) or 'none'}."
                f"\n{len(low)} of {len(skus)} have fewer than {at_least} available: {', '.join(low) or 'none'}."
                f"\nCount the side the question asks for; cite only its SKUs with more than 0 available.")
    return out


@read_tools.tool
def availability(ctx: RunContext[TrialDeps], store: str, skus: list[str], at_least: int = 0) -> str:
    """Same-day availability of SKUs at one store: max(on_hand - reserved, 0); a SKU the store does not list is 0.
    `store` is the store's record path or id. With `at_least` (the threshold N of an "at least N" or "fewer
    than N" question), it also splits the SKUs into those with at least N and those with fewer. Cite the store record (and the products) your answer rests on."""
    deps = ctx.deps
    found = _store_record(deps, store)
    path = found[0] if found else store
    deps.lookups += 1
    if found and deps.has_bin("/bin/availability"):
        res = deps.vm.exec(ExecRequest(path="/bin/availability", args=[path, *skus]))
        deps.seen.add(path)
        return f"/bin/availability {path} {' '.join(skus)}\n{exec_text(res)}"
    if not found:
        return f"no store record for {store!r}: give its record path or exact id"
    from ecom1.agent import data
    inventory = data.field(found[1], "inventory")
    if inventory is None:
        store_id = str(data.field(found[1], "id", "") or path.rsplit("/", 1)[-1].removesuffix(".json"))
        stock = _sql_stock(deps, store_id, skus)
        if stock is None:
            return (f"{path} carries no inventory and this workspace has no /bin/availability: inventory lives in the "
                    f"SQL projection here (store_inventory).")
        deps.seen.add(path)
        deps.stock_seen.update({k: stock.get(k, 0) for k in skus})
        return _availability_text(f"availability at {path} (SQL store_inventory)", skus, stock, at_least)
    stock = {i.get("sku"): max(int(i.get("on_hand", 0)) - int(i.get("reserved", 0)), 0) for i in inventory}
    deps.seen.add(path)
    deps.read.add(path)
    deps.stock_seen.update({k: stock.get(k, 0) for k in skus})
    return _availability_text(f"availability at {path} (from its inventory: on_hand - reserved)", skus, stock, at_least)
