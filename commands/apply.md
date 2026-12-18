---
description: Apply one suggested change by id, with a verified backup first. Undo with /cc-retrospect:undo. Ids such as guard-claude, rules-generator, uv-frozen.
---

```bash
uv run --quiet --project "${CLAUDE_PLUGIN_ROOT}" python "${CLAUDE_PLUGIN_ROOT}/scripts/dispatch.py" apply <change-id>
```
