"""Layout-independent access to workspace records: files only, no SQL, no fixed paths.

Workspaces store the same kinds of records under different folder names and nesting (DEV: `/proc/baskets/basket_001.json`;
PROD: `/proc/carts/cust-0104/basket-0043.json`, varying per trial). This layer never assumes a path:

- a record's **kind** comes from its fields (`classify`), so a folder's kind is learned by sampling one file (`discover`);
- a record is **found by id** with one exact-name `find` for `<id>.json`, wherever it is nested (`find_record`);
- **field names** that differ between layouts are read through aliases (`field`).
"""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field as dc_field

from bitgn.vm.ecom.ecom_pb2 import FindRequest, ListRequest, NodeKind, ReadRequest
from connectrpc.errors import ConnectError

KINDS = ("product", "basket", "payment", "return", "employee", "store", "customer")
ROOT = "/proc"
READ_WORKERS = 16

# Field aliases across layouts: canonical name -> names seen in records.
ALIASES = {
    "id": ("id", "ID"),
    "is_open": ("is_open", "isOpen"),
    "archived": ("archived", "basket_archived"),
    "lat": ("lat", "latitude"),
    "lon": ("lon", "longitude"),
    "name": ("name", "display_name", "product_name", "store_name"),
}


def field(rec: dict | None, name: str, default=None):
    """`rec[name]`, trying the known aliases for `name`."""
    if not rec:
        return default
    for key in ALIASES.get(name, (name,)):
        if key in rec:
            return rec[key]
    return default


def classify(rec) -> str | None:
    """The kind of a record, from its fields alone."""
    if not isinstance(rec, dict):
        return None
    keys = set(rec)
    if "sku" in keys and "price_cents" in keys:
        return "product"
    if "amount_cents" in keys and "customer_id" in keys:
        return "payment"
    if "payment_id" in keys and ("reason_code" in keys or "status" in keys) and "lines" not in keys:
        return "return"
    if "roles" in keys:
        return "employee"
    if "lines" in keys and "status" in keys and "customer_id" in keys:
        return "basket"
    if "inventory" in keys or {"isOpen", "is_open"} & keys or ({"lat", "lon", "city"} <= keys):
        return "store"
    if "email" in keys or "home_lat" in keys:
        return "customer"
    return None


@dataclass
class Layout:
    """Where each kind of record lives in this workspace: kind -> folders (top of each subtree)."""
    roots: dict[str, list[str]] = dc_field(default_factory=dict)

    def of(self, kind: str) -> list[str]:
        return self.roots.get(kind, [])

    def kind_of_path(self, path: str) -> str | None:
        for kind, roots in self.roots.items():
            if any(path == r or path.startswith(r.rstrip("/") + "/") for r in roots):
                return kind
        return None


def _list(vm, path: str):
    try:
        return list(vm.list(ListRequest(path=path)).entries)
    except ConnectError:
        return []


def read_json(vm, path: str):
    try:
        return json.loads(vm.read(ReadRequest(path=path)).content)
    except (ConnectError, ValueError):
        return None


def _first_json(vm, path: str, depth: int = 3) -> str | None:
    """Path of some .json file at most `depth` folders below `path`."""
    entries = _list(vm, path)
    for e in entries:
        if e.kind != NodeKind.NODE_KIND_DIR and e.name.endswith(".json"):
            return f"{path.rstrip('/')}/{e.name}"
    if depth > 0:
        for e in entries:
            if e.kind == NodeKind.NODE_KIND_DIR:
                found = _first_json(vm, f"{path.rstrip('/')}/{e.name}", depth - 1)
                if found:
                    return found
    return None


def discover(vm, root: str = ROOT) -> Layout:
    """Sample one record per folder under `root` and map kinds to folders. Folders that hold no records of their own
    (e.g. `/proc/checkout` containing `payments/`) are searched one level deeper."""
    layout = Layout()

    def visit(path: str, depth: int) -> None:
        sample = _first_json(vm, path, depth=4)
        kind = classify(read_json(vm, sample)) if sample else None
        if kind:
            layout.roots.setdefault(kind, []).append(path)
        elif depth > 0:
            for e in _list(vm, path):
                if e.kind == NodeKind.NODE_KIND_DIR:
                    visit(f"{path.rstrip('/')}/{e.name}", depth - 1)

    for e in _list(vm, root):
        if e.kind == NodeKind.NODE_KIND_DIR:
            visit(f"{root.rstrip('/')}/{e.name}", 1)
    return layout


def find_paths(vm, name: str, root: str = ROOT, limit: int = 10) -> list[str]:
    try:
        resp = vm.find(FindRequest(root=root, name=name, kind=NodeKind.NODE_KIND_FILE, limit=limit))
    except ConnectError:
        return []
    return list(getattr(resp, "paths", []) or [getattr(i, "path", i) for i in getattr(resp, "items", [])])


def find_record(vm, record_id: str, kind: str | None = None, root: str = ROOT) -> tuple[str, dict] | None:
    """(path, record) for an id such as `basket-0043` / `basket_001`, found by exact file name anywhere under `root`.
    With `kind`, only a record of that kind counts."""
    if not record_id:
        return None
    for path in find_paths(vm, f"{record_id}.json", root):
        rec = read_json(vm, path)
        if rec is not None and (kind is None or classify(rec) == kind):
            return path, rec
    return None


def _walk_files(vm, path: str) -> list[str]:
    out = []
    for e in _list(vm, path):
        child = f"{path.rstrip('/')}/{e.name}"
        if e.kind == NodeKind.NODE_KIND_DIR:
            out += _walk_files(vm, child)
        elif e.name.endswith(".json"):
            out.append(child)
    return out


def records(vm, layout: Layout, kind: str, where: dict | None = None) -> list[tuple[str, dict]]:
    """Every record of `kind` (optionally with fields equal to `where`), read in parallel.

    When a layout nests records under a folder named after the filtered value (PROD: `/proc/carts/<customer_id>/`),
    only that folder is read."""
    where = where or {}
    paths: list[str] = []
    for root in layout.of(kind):
        scoped = [f"{root.rstrip('/')}/{v}" for v in where.values() if isinstance(v, str)]
        hit = next((s for s in scoped if _list(vm, s)), None)
        paths += _walk_files(vm, hit or root)
    with ThreadPoolExecutor(READ_WORKERS) as pool:
        loaded = list(pool.map(lambda p: (p, read_json(vm, p)), paths))
    return [(p, r) for p, r in loaded
            if classify(r) == kind and all(field(r, k) == v for k, v in where.items())]
