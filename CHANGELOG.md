# Changelog

## Unreleased

Implements the Universal Research Algorithm, version 2.4.

- `--mode validation` for runs that test an existing claim under new conditions.
- `burhan dry -- COMMAND` rehearses the evaluation on development data with sealed files out of
  reach. Full and validation runs cannot freeze without a clean rehearsal of the frozen files
  as they stand (`--no-dry REASON` logs a deviation instead).
- Rule 17, and wider wording for rules 10 and 16. Their origin is in `docs/lessons.md`.
- A ledger expression may start with a minus sign.
- `burhan assume resolve --how measured` needs `--covers`, the cases the measurement covered.
- `burhan seal` records how long each file existed before sealing, `burhan freeze` writes a
  list of every file that already existed, and `burhan verify pack` gives both to the verifier
  with the coverage of each measured assumption.
- Wider wording for rules 3, 5, 8, 9 and 11, from the first independent verification of a run
  made with the kit.
- Gate G3 needs at least one logged search in `novelty.md` when G1 never ran (validation and
  pilot runs).
- Rules 8 and 11 widened again after Run 6: intervals between trained models include seed
  variance, and a must-not-move test covers every world the run tests.

## 0.1.0

First release. Implements the Universal Research Algorithm, version 2.3.

- `burhan` CLI: init, status, gate, assume, source, seal, freeze, eval, amend, verdict,
  evidence, render, check, verify, stats, hook.
- Claude Code plugin: seven skills, five agents, three hooks.
- Templates for the problem card, novelty log, claim and lens log.
- Docs: algorithm, rules, failure classes, lessons, lens, research types, CLI, integrations.
- Worked example: median-of-means against the mean.
