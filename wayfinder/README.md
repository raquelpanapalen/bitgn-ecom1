# Local issue tracker (wayfinder)

One markdown file per issue: `wayfinder/NNNN-slug.md`. The number is the issue id.

Frontmatter fields:

- `id`: issue number (matches the filename)
- `title`: the issue's name. Refer to issues by title, linking the file.
- `labels`: `wayfinder:map` or one of `wayfinder:research|prototype|grilling|task`
- `parent`: id of the map (tickets only)
- `blocked_by`: list of ids that must be closed first
- `assignee`: who claimed it (empty = unclaimed)
- `status`: `open` or `closed`

Resolution: append a `## Resolution` section (the resolution comment), set
`status: closed`, and add a line to the map's "Decisions so far".

Frontier = tickets with `status: open`, empty `assignee`, and every
`blocked_by` closed:

```bash
uv run python wayfinder/frontier.py
```
