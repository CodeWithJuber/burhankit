# Changelog

## Unreleased

### Sealed data

- `burhan check --without-data` is for a checkout without the held-out data, as in CI. A sealed file that is missing is a
  warning, and the output says that the data was not checked. A changed file is still an error.
- Two sealed files with the same content no longer stop the evaluation.
- A frozen file may have a space in its name. Write it in backticks on the card.
- A file name that is not UTF-8 is refused with a message before anything is sealed.
- When a copy of the run lost the permissions of the vault, the check names the command that closes it. On a drive that
  ignores permissions sealing works, and it says that they protect nothing there.
- `burhan seal` says to keep a copy of the data outside the folder.

### The hook for shell commands

- It refuses clean-ups that would delete the only copy of the sealed data or a record that git does not hold: `git clean -x`
  and `-X`, `git stash -u` and `-a`, `find ... -delete`, `find ... | xargs rm`. The message names a way to leave the run out.
- It looks at the path, not at the file name alone. With `data/test/labels.csv` sealed, `cat data/train/labels.csv` runs.
- A name in a commit message, in the text of `echo`, in a here-document that goes into a file, in a `grep` pattern or in the
  text given to `burhan` is no longer a read. When something on the line could run that text, it still counts.
- It now sees more ways into the vault: `echo "zcat ..." | sh`, `$(...)` inside quotes, a here-document given to `python3`.

## 0.2.0

It closes the holes that an outside review found, so a claim cannot outlive its
evidence. The rules now number 23, the same in `docs/rules.md`, in every run and in the research skill.

### Breaking

- The evaluation command is written on the card and frozen with it. `burhan eval` runs that command and
  refuses another one. The file it runs must be inside the run folder.
- A verdict needs a number from an evaluation that finished with exit code 0. After a rerun, an amendment or a
  changed result the verdicts and the verification are stale, and `burhan check` fails until they are done again.
- Each statement under Claim and Measured ends with its tests, `[tests: S1]`.
- `burhan promote LEVEL` writes the status. A typed level fails the check. `human_explained`, `peer_reviewed` and
  `accepted` need a person's approval, given at a terminal.
- `burhan verify record` needs a packed request, and `--independent` needs `--report FILE`.
- Every typed number in `claim.md` is an error. Before, only decimals and percentages were, unless
  `--strict-numbers` was given.
- `burhan seal` moves the file into `.burhan/vault`. A note stays in its place.
- `burhan stats compare` prints `interval` and `bootstrap_interval` in place of `ci95_low`, `ci95_high` and
  `ci_excludes_zero`. **If you relied on `ci_excludes_zero` with 3 to 10 runs, look at that result again:** the old
  interval was too narrow.
- Two tests on the card with the same id are refused. The same search twice counts once.
- Runs from before this version still open and pass their check with warnings. They stay at `claimed` until they run an
  evaluation that leaves a manifest.

### Evidence

- Every evaluation is on record before it starts and leaves a hashed manifest. The log is a hash chain.
- A test may carry its threshold as a rule, `{pass if E3 >= 10}`, and the tool gives the verdict.
- A ledger entry keeps the hash and the origin of its file. The rendered claim marks constants, exploratory numbers and
  numbers from typed input.
- `burhan check` compares `claim.rendered.md` with the claim, so the page people read cannot keep old text.
- `burhan failures` writes the failed tests into the claim.
- Statistics: strict input, a t interval as the one to report, exact permutation tests where possible,
  `paired-binary`, `wilson` and `seeds-items`. The measured coverage of each interval is in `docs/cli.md`.

### Thinking

- `burhan hypothesis`, `burhan link` and `burhan graph`: hypotheses with their tests, numbers, assumptions and sources. How
  one stands is worked out from its tests. One that is close to a recorded one needs a reason.
- The lens asks at the root question, at the gates and at stuck points, not at every state. A verse that does not exist is
  refused, and a skip is a full sentence.
- After five returns to the problem the run stops until a person decides.
- `burhan child`: a stuck part gets a run of its own, with limits on depth, questions and hours for the whole tree. Its
  answer is reported to the parent and passes no test there.
- `burhan checkpoint` and `burhan restore` save the run's files and put them back. What the run did stays on record.
  `burhan recover` says what a killed command left behind.

### Working with other tools

- `burhan export` and `burhan import` use one evidence format with Mizan Mind (`docs/evidence-v1.md`).
  `burhan init --from FILE` starts a run from a handoff. Imported material is stored as reported and proves nothing.
- `burhan receipt add` checks a ForgeKit receipt.
- `burhan review request`, `approve`, `reject` and `list` record a person's decisions. An agent cannot approve.
- Packages for Cursor, Codex, Gemini and hosts that read Agent Skills, built by `scripts/build.py`.

### Windows

- A character the console cannot show no longer stops a command.
- Every file is read and written as UTF-8, so Arabic, Urdu and other text works whatever the system uses.
- The tests pass on Windows and macOS.

## 0.1.1

Fixes for lost data and for ways past the hooks, on top of the changes below, which were never
released on their own.

- **`burhan dry` could delete sealed data for good.** A rehearsal that wrote a file with the name
  of a sealed file replaced it. The rehearsal's file is now kept as `NAME.from_rehearsal`, the
  sealed file goes back and is checked against its hash, and the rehearsal fails.
- **Anything logged while `burhan dry` or `burhan eval` ran was lost.** Commands now take a lock
  and read the state again before they write it.
- Two rehearsals cannot run at once, and a rehearsal that died can no longer hide sealed files
  behind a reused process id.
- Sealed files are set aside in every rehearsal, also after the evaluation has run.
- The hook reads a shell command the way a shell does. `burhan status && cat heldout.json`,
  `cat held*.json`, `grep -r x .` and `cp -r . /tmp` are refused, and so are shell writes to frozen
  files and to `.burhan/`. The Grep tool is covered. An agent working in a parent folder is held
  to the same rules.

Implements the Universal Research Algorithm, version 2.4.

- **The Quranic lens is on by default** in `burhan init`; `--lens none` turns it off.
- `burhan lens STATE ...` records the lens line for a state, and `burhan lens stuck --at STATE`
  a stuck point, which cannot be skipped. It turns the Quranic lens on in a run started without
  one. With a lens, `burhan check` and the Stop hook ask for a line (or a written skip) at every
  state the run has reached, and for a stuck point after a failed test or a planned jump; gates
  G1, G2 and G3 each need their own line. **Breaking for runs already started with
  `--lens quranic`:** record their lens lines before the next check.
- `burhan adjust --at STATE --change "..." --step +10|+20|-10|half|jump` records a step shift at
  any state. The signed step in the Adjust rule now grows in the direction that is working.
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
