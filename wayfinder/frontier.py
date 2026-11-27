"""Print the frontier: open, unclaimed tickets whose blockers are all closed."""

import re
from pathlib import Path

HERE = Path(__file__).parent


def frontmatter(path: Path) -> dict:
    text = path.read_text()
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    meta = {}
    for line in (m.group(1) if m else "").splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta


def ids(value: str) -> list[str]:
    return re.findall(r"\d+", value or "")


issues = {frontmatter(p).get("id"): (p, frontmatter(p)) for p in sorted(HERE.glob("[0-9]*.md"))}
for iid, (path, meta) in issues.items():
    if "wayfinder:map" in meta.get("labels", ""):
        continue
    blockers = ids(meta.get("blocked_by", ""))
    open_blockers = [b for b in blockers if issues.get(b, (None, {}))[1].get("status") != "closed"]
    state = meta.get("status")
    claimed = meta.get("assignee")
    tag = "frontier" if state == "open" and not claimed and not open_blockers else (
        "closed" if state == "closed" else "claimed" if claimed else f"blocked by {', '.join(open_blockers)}")
    print(f"{iid:>4}  {tag:<16} {meta.get('labels', ''):<20} {meta.get('title')}  ({path.name})")
