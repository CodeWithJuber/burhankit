---
name: status
description: Show where the current Burhan research run stands and the next required step.
---

The tool is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/burhan"`, written below as `burhan`.
If that path still shows a variable, you are not in Claude Code. Then use
`python3 FOLDER/scripts/burhan`, where FOLDER is the nearest folder above this file that holds
`scripts/burhan`. If there is none, use the installed `burhan` command.

Run `burhan status` and report it plainly: gates, whether
the card is frozen, verdicts, open assumptions, deviations, verification and the next step.
If no run exists in this folder, say so and offer `/burhan:start`.
