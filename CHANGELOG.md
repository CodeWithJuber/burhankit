# Changelog

## Unreleased

Implements the Universal Research Algorithm, version 2.4.

- `--mode validation` for runs that test an existing claim under new conditions.
- `burhan dry -- COMMAND` rehearses the evaluation on development data with sealed files out of
  reach. Full and validation runs cannot freeze without a clean rehearsal of the frozen files
  as they stand (`--no-dry REASON` logs a deviation instead).
- Rule 17, and wider wording for rules 10 and 16. Their origin is in `docs/lessons.md`.
- A ledger expression may start with a minus sign.

## 0.1.0

First release. Implements the Universal Research Algorithm, version 2.3.

- `burhan` CLI: init, status, gate, assume, source, seal, freeze, eval, amend, verdict,
  evidence, render, check, verify, stats, hook.
- Claude Code plugin: seven skills, five agents, three hooks.
- Templates for the problem card, novelty log, claim and lens log.
- Docs: algorithm, rules, failure classes, lessons, lens, research types, CLI, integrations.
- Worked example: median-of-means against the mean.
