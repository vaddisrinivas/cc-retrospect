---
description: Show current config values: pricing, thresholds, hints, data paths. Verify overrides from config.env are loading.
---

```bash
uv run --quiet --project "${CLAUDE_PLUGIN_ROOT}" python "${CLAUDE_PLUGIN_ROOT}/scripts/dispatch.py" config
```
