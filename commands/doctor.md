---
description: Diagnose the cc-retrospect install: hooks, reports, cache and command files.
---

Run:
```bash
uv run --quiet --project "${CLAUDE_PLUGIN_ROOT}" python "${CLAUDE_PLUGIN_ROOT}/scripts/dispatch.py" doctor "$@"
```
