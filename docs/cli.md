# Command reference

![Commands for planning, confirming, reporting, and verifying a full empirical research run.](../assets/diagrams/12-cli-command-lifecycle.webp)

`burhan status` always prints the next step. Every action is appended to `.burhan/log.jsonl`.

| Command | What it does |
| --- | --- |
| `burhan init [DIR] --type T --mode M --lens L` | Start a run: `card.md`, `novelty.md`, `claim.md`, `evidence.json`, `AGENTS.md`, and `lens.md`. The lens is `quranic` by default; `--lens none` turns it off |
| `burhan status` | Gates, freeze, verdicts, open assumptions, deviations, verification, next step |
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
| `burhan eval [--reason "..."] -- COMMAND` | Run the frozen evaluation. A second run needs a reason and becomes a deviation |
| `burhan amend FILE --reason "..."` | Unlock a frozen file and log deviation `D1`, `D2` ... |
| `burhan verdict ID pass\|fail [--evidence E1,E2]` | Record the outcome of a test on the card |
| `burhan evidence add ID --source file.json#key.path` | A number read from a JSON results file |
| `burhan evidence add ID --expr "100 * (1 - E1 / E2)"` | A number computed from other ledger entries. It may start with a minus sign |
| `burhan evidence add ID --const 3` | A design constant |
| `burhan evidence show` | Every ledger entry with its current value |
| `burhan render` | Write `claim.rendered.md` with numbers filled in and a provenance table |
| `burhan check [--strict-numbers]` | Run every machine check. Exit code 1 on any failure |
| `burhan verify pack` | Write `verification_request.md`, failed tests first |
| `burhan verify record --by NAME --result confirmed\|partly\|refuted [--independent]` | Record the verifier's outcome |
| `burhan stats compare --a 1,2,3 --b 2,3,4 [--paired]` | Mean difference with a t interval, a bootstrap interval, a permutation p, effect size and spread. `b` is the baseline |
| `burhan stats paired-binary --a 1,1,0 --b 1,0,0` | The same tasks passed or failed under two methods: exact McNemar test, with ties counted |
| `burhan stats wilson --passed 8 --total 10` | A pass rate with its Wilson interval |
| `burhan stats seeds-items --a '1,0,1;1,1,1' --b '0,0,1;1,0,1' [--paired]` | Several seeds scored on the same items: an interval that covers new seeds and new items |
| `burhan stats holm --p 0.01,0.04` | Holm-adjusted p-values |
| `burhan stats ... --from FILE.json#KEY [--out FILE]` | Read the values from a file, and save the result with its inputs. See [Statistics](#statistics) |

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

Gates passed (unless a pilot). Card frozen. Frozen files unchanged, or amended with a logged
deviation. Sealed files unchanged. A verdict for every test. Claim has a status line and
every required section. Every failed test reported under "What failed". No typed decimals or
percentages. Every placeholder resolves. Open assumptions listed under Conjecture or Open.
Every deviation id reported. Every cited link logged as opened. Status no higher than the
verification allows. With a lens: a recorded lens line (or written skip) for S0, S1, G1 and G2
when gated, S2 to S7 and S9; D, A and a stuck point when any test failed; a stuck point after
any `jump`; S8 for a status of `independently_checked` or higher. `burhan gate g1`, `g2` and
`g3` each need their own line first.

## Run folder

![Run files grouped into the plan and rules, evidence and claim, and CLI state and audit records.](../assets/diagrams/11-run-folder-architecture.webp)
