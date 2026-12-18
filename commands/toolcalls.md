---
description: Browse tool call history across sessions. Flags: --project NAME, --days N.
---

Run:
```bash
uv run --quiet --project "${CLAUDE_PLUGIN_ROOT}" python "${CLAUDE_PLUGIN_ROOT}/scripts/dispatch.py" toolcalls "$@"
```
