---
description: Clear all cached data: sessions, state, trends, compactions. Forces full re-scan on next command.
---

```bash
uv run --quiet --project "${CLAUDE_PLUGIN_ROOT}" python "${CLAUDE_PLUGIN_ROOT}/scripts/dispatch.py" reset
```
