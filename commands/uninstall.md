---
description: Remove cc-retrospect hooks and plugin registration from settings.json.
---

```bash
uv run --quiet --project "${CLAUDE_PLUGIN_ROOT}" python "${CLAUDE_PLUGIN_ROOT}/scripts/dispatch.py" uninstall
```
