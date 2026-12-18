---
description: Preview an AGENTS.md generated from CLAUDE.md (diff only). --write goes through apply, so it is backed up and undoable.
---

```bash
uv run --quiet --project "${CLAUDE_PLUGIN_ROOT}" python "${CLAUDE_PLUGIN_ROOT}/scripts/dispatch.py" parity "$@"
```
