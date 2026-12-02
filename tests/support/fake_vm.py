"""An in-memory ECOM runtime for offline tests: list, read, find and stat over a dict of files or a snapshot folder."""

from pathlib import Path

from bitgn.vm.ecom.ecom_pb2 import (
    FindResponse, ListResponse, NodeKind, ReadResponse,
)
from connectrpc.code import Code
from connectrpc.errors import ConnectError


class FakeVM:
    def __init__(self, files: dict[str, str]):
        self.files = {("/" + p.lstrip("/")): c for p, c in files.items()}

    @classmethod
    def from_snapshot(cls, files_dir: Path) -> "FakeVM":
        return cls({"/" + str(p.relative_to(files_dir)): p.read_text(errors="replace")
                    for p in files_dir.rglob("*") if p.is_file()})

    def _children(self, path: str) -> dict[str, bool]:
        prefix = path.rstrip("/") + "/"
        out: dict[str, bool] = {}
        for f in self.files:
            if f.startswith(prefix):
                head, _, rest = f[len(prefix):].partition("/")
                out[head] = out.get(head, False) or bool(rest)
        return out

    def list(self, req):
        kids = self._children(req.path)
        if not kids:
            raise ConnectError(Code.NOT_FOUND, "list failed: not found")
        return ListResponse(entries=[ListResponse.Entry(name=n, kind=NodeKind.NODE_KIND_DIR if d else
                                                        NodeKind.NODE_KIND_FILE) for n, d in sorted(kids.items())])

    def read(self, req):
        if req.path not in self.files:
            raise ConnectError(Code.NOT_FOUND, "read failed: not found")
        return ReadResponse(content=self.files[req.path])

    def find(self, req):
        root = req.root.rstrip("/") + "/"
        hits = [f for f in sorted(self.files) if f.startswith(root) and f.rsplit("/", 1)[1].lower() == req.name.lower()]
        return FindResponse(paths=hits[: req.limit or None])

    def exec(self, req):
        """No /bin tools offline: like a workspace without the tool."""
        raise ConnectError(Code.NOT_FOUND, f"exec failed: {req.path} not found")
