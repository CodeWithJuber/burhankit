# Command reference

![Commands for planning, confirming, reporting, and verifying a full empirical research run.](../assets/diagrams/12-cli-command-lifecycle.webp)

`burhan status` always prints the next step. Every action is appended to `.burhan/log.jsonl`.
Each line there carries the hash of the line before it, and the last hash is kept in
`.burhan/state.json`. `burhan check` reports a line that was edited, removed, moved or cut off.
This makes the log tamper-evident, not tamper-proof: someone who rewrites the log and the state
together leaves no trace here.

Runs started by this version have `"schema": 2` in `.burhan/state.json`. Older runs still pass
`burhan check`. What a new run treats as an error is a warning there, and their status stays at
`claimed` until they run an evaluation that leaves a manifest.

| Command | What it does |
| --- | --- |
| `burhan init [DIR] --type T --mode M --lens L` | Start a run: `card.md`, `novelty.md`, `claim.md`, `evidence.json`, `AGENTS.md`, and `lens.md`. The lens is `quranic` by default; `--lens none` turns it off. A project that already has an `AGENTS.md` keeps it: the rules go to `AGENTS.burhan.md`, and one line is added that points there |
| `burhan status` | Rules file, gates, freeze, verdicts, what is stale, open assumptions, deviations, verification, next step |
| `burhan promote LEVEL` | Check the proof for a status level, record it, and write the Status line in `claim.md` |
| `burhan gate g1 --verdict new\|open\|variant\|known [--provisional]` | Novelty gate. Needs 10 logged searches (3 in light mode) |
| `burhan gate g2 --scores N,S,G,M,F --by NAME [--standard "..."]` | Worth gate. Pass at 7 or more, no zero on novelty or significance |
| `burhan gate g3` | Before the claim: all checks, verification, a fresh search |
| `burhan assume add "..."` / `resolve ID --how measured\|sourced\|dropped --evidence "..." [--covers "..."]` / `list` | The assumptions log. `--how measured` needs `--covers`: the cases the measurement covered |
| `burhan source add URL` | Log a source you opened |
| `burhan lens STATE --passage P --source "translation; tafsir" --action "..."` or `--skip REASON` | Record the lens line for a state. `burhan lens stuck --at STATE ...` records a stuck point, which cannot be skipped. Turns the Quranic lens on if the run has none |
| `burhan adjust --at STATE --change "..." --step +10\|+20\|-10\|half\|jump [--before G] [--after G] [--why "..."]` | Record a step shift, at any state. A `jump` makes a stuck lens line required. A step of 10 turns the thinking 36° of a full 360° turn; say in `--change` what shifted |
| `burhan seal FILE...` | Seal held-out data until the frozen evaluation. Records how long each file existed before sealing |
| `burhan dry -- COMMAND` | Rehearse the evaluation on development data. Sealed files are moved out of reach while it runs |
| `burhan freeze [--no-sealed REASON] [--no-dry REASON]` | Lock the card and the files it lists under "Frozen files". Full and validation runs need a clean rehearsal of those files as they stand |
| `burhan eval [--reason "..."] [-- COMMAND]` | Run the evaluation command frozen on the card. A command typed here must be the same one. A second run needs a reason and becomes a deviation |
| `burhan amend FILE --reason "..."` | Unlock a frozen file and log deviation `D1`, `D2` ... Every verdict is then stale until the evaluation has run again. An amend may reword a test, not remove it |
| `burhan verdict ID [pass\|fail] --evidence E1,E2` | Record the outcome of a test on the card. At least one id must be a number from the latest evaluation. With a rule on the card, the tool gives the verdict and refuses a different one |
| `burhan verdict ID pass\|fail --manual "how"` | Math and review runs only: a verdict judged by hand. It is labelled, and cannot carry a status above `claimed` without an independent verifier's report |
| `burhan failures` | Write one line for each failed test under "What failed" in `claim.md` |
| `burhan evidence add ID --source file.json#key.path` | A number read from a JSON results file |
| `burhan evidence add ID --expr "100 * (1 - E1 / E2)"` | A number computed from other ledger entries. It may start with a minus sign |
| `burhan evidence add ID --const 3` | A design constant |
| `burhan evidence show` | Every ledger entry with its current value |
| `burhan render` | Write `claim.rendered.md` with numbers filled in and a provenance table |
| `burhan check [--strict-numbers] [--unless-draft]` | Run every machine check. Exit code 1 on any failure. `--unless-draft` says nothing while the claim is a draft, for git hooks |
| `burhan verify pack` | Write `verification_request.md`: failed tests first, then deviations and what changed since the freeze |
| `burhan verify record --by NAME --result confirmed\|partly\|refuted [--independent] [--report FILE]` | Record the verifier's outcome. `--independent` needs the report, a file in the run folder; its hash is stored |
| `burhan stats compare --a 1,2,3 --b 2,3,4 [--paired] [--out FILE]` | Mean difference, bootstrap interval, permutation p, spread |
| `burhan stats holm --p 0.01,0.04` | Holm-adjusted p-values |

Exit codes: 0 when the command did its work, 1 when a check or a rule refused it, 2 for a command
or option that does not exist, 130 when it was interrupted. `burhan eval` returns the exit code
of the evaluation. A value may start with a minus sign: `--const -3`, `--a -1,2`.

## The evaluation

The card has a section "Evaluation command": one command on one line, run without a shell. The
file it runs must be listed under "Frozen files", inside the run folder. `echo evaluate.py` is
refused, because it mentions the file and does not run it.

`burhan eval` saves a record in `.burhan/state.json` before the command starts, with the status
`started`. It becomes `finished` when the command ends. If the process was killed, the next
command marks it `interrupted`. In every case the sealed data counts as opened.

Each evaluation leaves a manifest, `.burhan/eval_N.json`: the command, the hashes of the frozen
files, the sealed files, the log and every file the command wrote, the Python version, the
platform, the exit code and the times. The hash of the manifest is kept in the state.

A test on the card may end with a rule on ledger ids, such as `{pass if E3 >= 10}`. It may use
`<`, `<=`, `>`, `>=`, `==` and `and`. The rule says when the test passes, for a kill test too.
The rule freezes the threshold. It does not freeze what `E3` means, so say that in the test.

## Stale records

A verdict stores the hashes of what it rests on: the frozen tests and files, the evaluation, and
the ledger entries it cites with their values and source files. A verification also stores the
claim text. When one of them changes, the record is stale: `burhan check`, `burhan status` and
`burhan gate g3` name it and say what changed. Judging the test again replaces the record. The old
one stays under `history` in the state.

## Status levels

`burhan promote LEVEL` writes the Status line. A status typed by hand without its record is an
error, and so is a status line that is missing or cannot be read. A lower level or `draft` may
always be typed. `burhan check` tests the proof again each time.

| Level | What it needs |
| --- | --- |
| `claimed` | Every check below |
| `machine_checked`, `independently_checked` | Also an evaluation that finished with exit code 0, and an independent verification whose report is in the run folder. A run with no evaluation command needs the verification only |
| `human_explained`, `peer_reviewed`, `accepted` | Also a person's recorded approval of the claim as it now stands |

## The ledger

![Evaluation results feed ledger entries, which populate claim placeholders and yield a report with numerical provenance.](../assets/diagrams/05-evidence-ledger.webp)

`evidence.json` maps an id to one of three things:

```json
{
  "E1": {"source": "results.json#model.error", "note": "held-out error"},
  "E2": {"source": "results.json#seeds.2"},
  "E3": {"expr": "100 * (1 - E1 / mean([E2, E1]))"},
  "C1": {"const": 3, "note": "number of seeds"}
}
```

Sources are JSON files; the path after `#` uses dots, with numbers for list positions.
Expressions allow `+ - * / **`, brackets, lists, and `min max abs round sum len mean median
stdev sqrt`. Nothing else is evaluated.

In `claim.md`, write `{{E1}}` or give a Python format: `{{E1:.2f}}`, `{{E3:.1f}}`.

## What `burhan check` checks

Log chain and evaluation manifests unchanged. Gates passed (unless a pilot). Card frozen. Frozen
files unchanged, or amended with a logged deviation and evaluated again. Sealed files unchanged.
A verdict for every test, and none of them stale. Claim has one readable status line and every
required section. "What failed" holds exactly the lines `burhan failures` writes. Every statement
under Claim and Measured ends with the tests it rests on, like `[tests: S1, K1]`, and none of
those is unknown, failed, missing or stale. No typed decimals or percentages. Every placeholder
resolves. Open assumptions listed under Conjecture or Open. Every deviation id reported. Every
cited link logged as opened, in full and outside comments. Status recorded by `burhan promote`,
with its proof still in place. With a lens: a recorded lens line (or written skip) for S0, S1, G1 and G2
when gated, S2 to S7 and S9; D, A and a stuck point when any test failed; a stuck point after
any `jump`; S8 for a status of `independently_checked` or higher. `burhan gate g1`, `g2` and
`g3` each need their own line first.

## Run folder

![Run files grouped into the plan and rules, evidence and claim, and CLI state and audit records.](../assets/diagrams/11-run-folder-architecture.webp)
