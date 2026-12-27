---
name: status
description: Show where the current Burhan research run stands and the next required step.
---

Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/burhan" status` and report it plainly: gates, whether
the card is frozen, verdicts, open assumptions, deviations, verification and the next step.
If no run exists in this folder, say so and offer `/burhan:start`.
