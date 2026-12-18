---
description: Undo a change made by apply: restore its backup from ~/.cc-retrospect/backups/.
---

```bash
uv run --quiet --project "${CLAUDE_PLUGIN_ROOT}" python "${CLAUDE_PLUGIN_ROOT}/scripts/dispatch.py" undo <change-id>
```
