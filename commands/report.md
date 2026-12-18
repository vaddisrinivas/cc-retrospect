---
description: Build the local HTML report for Claude Code and Codex and serve it on 127.0.0.1 with Apply and Undo per suggested change.
---

Flags: `--ui inbox|editorial|command|cards|classic` (default `inbox`), `--harness claude|codex|all`, `--no-serve`, `--open`, `--notify`, `--markdown` (legacy text report), `--json`, `--project NAME`, `--days N`.
All five views are written as `ui-<name>.html`; `--ui` only picks the landing page. The server listens on http://127.0.0.1:8737/ (`--port N` or `REPORT__PORT`; a busy port falls back to a free one).

```bash
uv run --quiet --project "${CLAUDE_PLUGIN_ROOT}" python "${CLAUDE_PLUGIN_ROOT}/scripts/dispatch.py" report "$@"
```
