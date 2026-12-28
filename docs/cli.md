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
| `burhan gate g1 --verdict new\|open\|variant\|known [--provisional]` | Novelty gate. Needs 10 different searches (3 in light mode), each with a date and the place searched. The same query twice counts once. `--provisional` says the coverage was limited, and the claim must then use that word. A lower `--min-searches` also needs `--provisional` |
| `burhan gate g2 --scores N,S,G,M,F --by NAME [--standard "..."]` | Worth gate. Pass at 7 or more, no zero on novelty or significance. After more than five returns from G1 or G2 the run stops until a person records a decision |
| `burhan gate g3` | Before the claim: all checks, verification, a fresh search |
| `burhan assume add "..."` / `resolve ID --how measured\|sourced\|dropped --evidence "..." [--covers "..."]` / `list` | The assumptions log. `--how measured` needs `--covers`: the cases the measurement covered |
| `burhan source add URL` | Log a source you opened |
| `burhan lens STATE --passage P --source "translation; tafsir" --action "..."` or `--skip REASON` | Record the lens line for a state. `--passage` takes `S:V`, `S:V-V` or a hadith collection and number; a verse that does not exist is refused. `--skip` takes a full sentence. `burhan lens stuck --at STATE ...` records a stuck point, which cannot be skipped. Turns the Quranic lens on if the run has none |
| `burhan adjust --at STATE --change "..." --step +10\|+20\|-10\|half\|jump [--before G] [--after G] [--why "..."]` | Record one small change to the approach, at any state; say in `--change` what changed. The number is a label for its size (10 is also written as 36°). A `jump` makes a stuck lens line required |
| `burhan seal FILE... [--reason TEXT]` | Move held-out data into the vault until the frozen evaluation. Records how long each file existed before sealing. After the freeze, new or changed data needs `--reason` and is a deviation. After an evaluation nothing can be sealed |
| `burhan unseal --restore FILE` | After an evaluation only: bring back the sealed copy of a file that a script changed or deleted. The file that was there is kept as `FILE.replaced` |
| `burhan dry -- COMMAND` | Rehearse the evaluation on development data. Sealed files are out of reach while it runs. It may differ from the evaluation command on the card only in data arguments: which file it reads or writes, or which split |
| `burhan freeze [--no-sealed REASON] [--no-dry REASON]` | Lock the card and the files it lists under "Frozen files". Full and validation runs need a clean rehearsal of those files as they stand |
| `burhan eval [--reason "..."] [-- COMMAND]` | Run the evaluation command frozen on the card. A command typed here must be the same one. A second run needs a reason and becomes a deviation |
| `burhan amend FILE --reason "..."` | Unlock a frozen file and log deviation `D1`, `D2` ... Every verdict is then stale until the evaluation has run again. An amend may reword a test, not remove it |
| `burhan verdict ID [pass\|fail] --evidence E1,E2` | Record the outcome of a test on the card. At least one id must be a number from the latest evaluation. With a rule on the card, the tool gives the verdict and refuses a different one |
| `burhan verdict ID pass\|fail --manual "how"` | Math and review runs only: a verdict judged by hand. It is labelled, and cannot carry a status above `claimed` without an independent verifier's report |
| `burhan failures` | Write one line for each failed test under "What failed" in `claim.md` |
| `burhan evidence add ID --source file.json#key.path` | A number read from a JSON file inside the run folder. The entry keeps the file's hash and where it came from. When the file changes, the entry stops working until it is recorded again; a result edited after its evaluation is refused |
| `burhan evidence add ID --expr "100 * (1 - E1 / E2)"` | A number computed from other ledger entries. It may start with a minus sign. Numbers only, up to 500 characters |
| `burhan evidence add ID --const 3` | A number that was chosen: a seed count, a size, a limit. The claim says "constant" beside it |
| `burhan evidence show` | Every ledger entry with its current value |
| `burhan render` | Write `claim.rendered.md` with numbers filled in and a provenance table. A number that the evaluation did not measure carries a word beside it: `(constant)`, `(exploratory)`, `(from typed numbers)` |
| `burhan check [--strict-numbers] [--unless-draft]` | Run every machine check. Exit code 1 on any failure. `--unless-draft` says nothing while the claim is a draft, for git hooks |
| `burhan verify pack` | Write `verification_request.md`: failed tests first, then deviations and what changed since the freeze |
| `burhan verify record --by NAME --result confirmed\|partly\|refuted [--independent] [--report FILE]` | Record the verifier's outcome. `--independent` needs the report, a file in the run folder; its hash is stored |
| `burhan stats compare --a 1,2,3 --b 2,3,4 [--paired]` | Mean difference with a t interval, a bootstrap interval, a permutation p, effect size and spread. `b` is the baseline |
| `burhan stats paired-binary --a 1,1,0 --b 1,0,0` | The same tasks passed or failed under two methods: exact McNemar test, with ties counted |
| `burhan stats wilson --passed 8 --total 10` | A pass rate with its Wilson interval |
| `burhan stats seeds-items --a '1,0,1;1,1,1' --b '0,0,1;1,0,1' [--paired]` | Several seeds scored on the same items: an interval that covers new seeds and new items |
| `burhan stats holm --p 0.01,0.04` | Holm-adjusted p-values |
| `burhan stats ... --from FILE.json#KEY [--out FILE]` | Read the values from a file, and save the result with its inputs. See [Statistics](#statistics) |
| `burhan review request GATE [--note "..."]` | Ask a person to decide. GATE is `g1`, `g2`, `g3`, `pivot`, `park`, `returns`, `claim`, `human_explained`, `peer_reviewed` or `accepted`. `burhan check` fails until the decision is made |
| `burhan review approve GATE` / `reject GATE` | The decision. It needs a person at a terminal, a name, a reason of at least five words, and a code shown on the screen. It goes stale when its subject changes |
| `burhan review list` | Every decision, and what is still waiting |
| `burhan export [--out FILE]` | Write the run as one evidence statement, with its open limits ([format](evidence-v1.md)). Without `--out` it is printed |
| `burhan import FILE` | Store a handoff, a replay or another run's evaluation as reported material. It sets no verdict, no ledger entry and no status |
| `burhan receipt add FILE [--forge COMMAND]` | Check a ForgeKit receipt (the output of `forge verify --json`) and store the answer. Exit code 1 when it proves nothing |
| `burhan receipt list` | Every receipt, and whether it still counts |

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

On Linux and macOS, a script that outlives a killed `burhan eval` keeps the evaluation on record as
running until it ends. Windows cannot pass the lock on, so there the evaluation is marked `interrupted`
while the script may still be running. Stop it before you go on.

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

## Sealed data

`burhan seal data/test.csv` stores a compressed copy in `.burhan/vault/`, reads it back, compares its
hash, and only then removes the original. A note, `data/test.csv.sealed`, stays in its place and says
what it is. `cat data/*`, `grep -r` or a listing of the folder now find no readable copy.

`burhan eval` puts the file back just before the frozen evaluation runs. It stays there, because the
data is then open. The vault copy is kept, so a script that overwrites the file cannot lose it:
`burhan unseal --restore data/test.csv` brings it back.

What this does and does not do:

- It stops accidents and shortcuts. It is not a lock: an agent or a person with a shell can still
  unpack the vault. The agent hooks refuse commands that name it, and no hook sees everything.
- It removes one file. Copies elsewhere, other names of the same file (hard links) and versions in git
  history stay as they are.
- The vault has its own `.gitignore`, so sealed data does not reach a repository through it. Keep your
  own backup of data you cannot get again.
- To stop a run and take the data back without an evaluation, a person can unpack the copy with
  `gzip -dc .burhan/vault/HASH.gz > FILE`. The hash is in the note.

Runs from before version 0.2 keep their sealed files in place, as before.

## The ledger

![Evaluation results feed ledger entries, which populate claim placeholders and yield a report with numerical provenance.](../assets/diagrams/05-evidence-ledger.webp)

`evidence.json` maps an id to one of three things:

```json
{
  "E1": {"source": "results.json#model.error", "sha": "3f0c...", "origin": "eval:1", "note": "held-out error"},
  "E2": {"source": "results.json#seeds.2", "sha": "3f0c...", "origin": "eval:1"},
  "E3": {"expr": "100 * (1 - E1 / mean([E2, E1]))"},
  "C1": {"const": 3, "note": "number of seeds"}
}
```

Add entries with `burhan evidence add`, not by hand: it fills in `sha` and `origin`. Sources are
JSON files inside the run folder; the path after `#` uses dots, with numbers for list positions.
Expressions allow `+ - * / **` on numbers, lists, and `min max abs round sum len mean median
stdev sqrt`. Nothing else is evaluated. Text, NaN and infinity are refused, and so are sizes that
would hang the tool.

`origin` says where the file came from. The tool works it out from the hashes the evaluation left,
so typing another value does not help.

| Origin | Meaning | In the rendered claim |
| --- | --- | --- |
| `eval:1` | Written by evaluation 1, which finished cleanly | nothing added. `(from an earlier evaluation)` when a later one did not write the file again |
| `stats` | Written by `burhan stats` | the same as its inputs: nothing for evaluation results, `(from typed numbers)` when a value was typed |
| `other` | Any other file | `(exploratory)`. It cannot support a verdict |

In `claim.md`, write `{{E1}}` or give a Python format: `{{E1:.2f}}`, `{{E3:.1f}}`.

Every typed number in the claim is an error: counts (`95 out of 100`), units (`400ms`, `3.2x`),
ranges, and numbers in code spans too. A result goes in with `--source`, a chosen number with
`--const`. Left alone: ids such as S1, E3 or D1, ISO dates, headings, link targets, list numbers, and
names such as `v2.3` or `ResNet-50`. Numbers written as words are not checked, because "one" and
"two" are mostly ordinary prose. In runs from before version 0.2 only decimals and percentages are
errors, and `--strict-numbers` turns the rest on.

## Statistics

Type the values, or read them from a JSON file with `--from FILE.json#KEY`. Give `--from` once for
each input, `a` first and then `b`. Or give it once for a key that holds both: `{"a": [...], "b": [...]}`.
`wilson` also takes a list of passes and fails. Write a list that starts with a minus sign as `--a=-1,2`.

Empty lists, text, NaN, infinity and p-values outside 0 to 1 are refused with one line and exit code 1.
So is one run per side, because a single run cannot show how much runs vary. Sealed data is refused
until the evaluation has opened it.

### What `compare` prints

| Key | Meaning |
| --- | --- |
| `interval` | The 95% interval to report: paired t with `--paired`, Welch t without. It assumes roughly normal data. `excludes_zero` belongs to this interval. All its numbers are null, with a `reason`, when the runs never vary |
| `bootstrap_interval` | A second opinion (BCa bootstrap). A `note` says when it fell back to the plain percentile method |
| `p_permutation` | Two-sided permutation p. `p_method` says `exact` when every rearrangement was counted, up to 200,000 of them. Otherwise it is `sampled`, and `p_arrangements` says how many were drawn |
| `smallest_possible_p` | The smallest p this design can give, from the group sizes, the pairs and the ties in the data |
| `relative_change` | The difference divided by the size of the baseline, so an improvement on a negative baseline is positive. Null, with `relative_change_reason`, when the baseline or its interval includes zero |
| `effect_size` | The difference divided by the standard deviation: of the differences with `--paired`, pooled over both groups without. Not corrected for small samples |

Two-sided means: how many rearrangements give a difference at least this large, whatever its sign.
Two groups of equal size can swap places, so without ties the smallest p is 2 divided by the number of
rearrangements. Groups of different sizes cannot, so there it is 1 divided by that number. For 2
against 3 runs that is 0.1. A sampled p is `(b + 1) / (n + 1)`, so it is never zero.

### How far the intervals can be trusted

A 95% interval should hold the true value 95 times in 100. `python3 tests/stats_coverage.py --full`
checks that on simulated data: 4,000 data sets per cell, 2,000 resamples each (the command draws 10,000),
a simulation error of about 0.7 points. Each cell shows **t interval / BCa bootstrap / the interval version 0.1.1 printed**.
Skewed data is log-normal. Heavy-tailed data is Student t with 3 degrees of freedom.

Paired runs. The shape is that of the differences:

| n | normal | skewed | heavy-tailed |
| --- | --- | --- | --- |
| 3 | 94.9 / 71.7 / 74.2 | 84.9 / 62.5 / 64.5 | 96.7 / 71.6 / 75.4 |
| 4 | 94.9 / 80.0 / 79.8 | 81.7 / 68.0 / 67.1 | 96.8 / 78.4 / 79.5 |
| 5 | 95.2 / 84.6 / 85.0 | 82.2 / 74.5 / 72.8 | 96.7 / 81.9 / 83.1 |
| 10 | 94.9 / 89.7 / 89.8 | 84.9 / 83.7 / 80.9 | 95.9 / 85.9 / 88.8 |
| 20 | 95.0 / 92.4 / 92.6 | 86.6 / 87.1 / 85.4 | 96.0 / 89.0 / 92.1 |

Two separate groups of n runs, both with the same shape:

| n | normal | skewed | heavy-tailed |
| --- | --- | --- | --- |
| 3 | 96.5 / 80.4 / 80.2 | 98.2 / 79.2 / 80.8 | 97.5 / 79.9 / 81.0 |
| 4 | 96.0 / 85.1 / 85.7 | 98.2 / 82.7 / 84.5 | 96.9 / 82.2 / 83.5 |
| 5 | 94.9 / 87.4 / 87.5 | 97.7 / 83.0 / 86.8 | 96.6 / 84.9 / 86.8 |
| 10 | 95.0 / 91.5 / 91.8 | 97.8 / 85.0 / 90.5 | 95.8 / 88.0 / 91.3 |
| 20 | 95.3 / 93.4 / 93.6 | 95.9 / 87.2 / 92.2 | 96.4 / 91.1 / 93.5 |

Two separate groups of n runs, one normal and the other as named:

| n | skewed | heavy-tailed |
| --- | --- | --- |
| 3 | 93.5 / 76.1 / 76.2 | 97.0 / 79.7 / 80.2 |
| 4 | 92.7 / 80.5 / 80.2 | 96.7 / 84.2 / 85.1 |
| 5 | 91.4 / 82.3 / 82.2 | 96.6 / 86.2 / 87.8 |
| 10 | 90.8 / 86.7 / 87.5 | 95.9 / 88.9 / 91.1 |
| 20 | 91.3 / 89.3 / 89.8 | 94.9 / 90.8 / 92.8 |

Where coverage is still poor:

- **Skewed differences between paired runs.** The t interval held the true value only 82 to 87% of
  the time, and 20 pairs did not fix it. No interval here is safe on such data. Look at the
  differences first. If one run is far from the rest, report every run and do not lean on the interval.
- **One skewed group against a normal one.** The t interval held it 91 to 94% of the time.
- **The bootstrap.** It is too narrow even on normal data: 72% for 3 pairs, 90% for 10, 92% for 20. BCa
  beat the plain percentile method by up to 3 points on skewed paired differences, and was about equal or
  worse elsewhere. Never report it alone.

For `seeds-items`, with 100 pass or fail items, 1,000 data sets per cell and an error of about 1.4 points:

| seeds per side | seeds do not differ | pass rate moves by 0.02 | pass rate moves by 0.1 |
| --- | --- | --- | --- |
| 2 | 99.8 | 99.7 | 97.0 |
| 3 | 100.0 | 99.8 | 97.5 |
| 5 | 100.0 | 100.0 | 98.3 |
| 10 | 100.0 | 99.7 | 97.4 |

This interval errs the other way. It is wider than it needs to be, so it can miss a small real difference.
It needs the same items, in the same order, for every seed on both sides. Use `--paired` when seed 1 of
`a` belongs with seed 1 of `b`.

### Keeping the result

`--out FILE` saves the result with a `provenance` block: the exact input values, where each came from,
the method, the random seed and the tool version. An input is either `typed`, or `file` with its name,
key and sha256. Inside a run the file must not replace anything `burhan stats` did not write, its inputs
must be files in the run folder, and its hash is recorded in the run state.

## What `burhan check` checks

Log chain and evaluation manifests unchanged. Gates passed (unless a pilot). Card frozen. Frozen
files unchanged, or amended with a logged deviation and evaluated again. Sealed files unchanged.
A verdict for every test, and none of them stale. Claim has one readable status line and every
required section. "What failed" holds exactly the lines `burhan failures` writes. Every statement
under Claim and Measured ends with the tests it rests on, like `[tests: S1, K1]`, and none of
those is unknown, failed, missing or stale. No typed numbers. Every placeholder
resolves, and no `{{` is left over. The word "provisional" when G1 was provisional, and no more than
five returns from G1 or G2 without a person's decision. Open assumptions listed under Conjecture or Open. Every deviation id reported. Every
cited link logged as opened, in full and outside comments. Status recorded by `burhan promote`,
with its proof still in place. With a lens: a recorded lens line (or written skip) for the root question
(S0 or S1), for each gate, and for a stuck point when a test failed or a `jump` was made. `burhan gate g1`, `g2` and
`g3` each need their own line first.

## Run folder

![Run files grouped into the plan and rules, evidence and claim, and CLI state and audit records.](../assets/diagrams/11-run-folder-architecture.webp)
