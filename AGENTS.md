# Notes for agents working on this repository

This repository is the Burhan research kit: a Python CLI (`src/burhan`), a Claude Code plugin
(`skills/`, `agents/`, `hooks/`, `.claude-plugin/`), docs and a worked example.

- Run `python3 -m unittest discover -s tests -v` before any commit. Run
  `python3 scripts/burhan check` inside `examples/median-of-means` too.
- Standard library only. Python 3.9 compatible.
- The rules agents follow when doing research with the kit are in
  `src/burhan/templates/AGENTS.md`. That file is copied into every run. Keep it, `docs/rules.md`
  and `skills/research/SKILL.md` in agreement.
- A new rule needs its origin in `docs/lessons.md`, an enforcing check and a test.
- Do not weaken a check to make something pass.
- Docs are written plainly: short sentences, no em dashes.
- Do not add a `bin/` folder at the top level, and do not add a `CLAUDE.md` at the root. Both
  break plugin loading in some hosts.
