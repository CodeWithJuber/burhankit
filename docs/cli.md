# Command reference

![Commands for planning, confirming, reporting, and verifying a full empirical research run.](../assets/diagrams/12-cli-command-lifecycle.webp)

`burhan status` always prints the next step. Every action is appended to `.burhan/log.jsonl`.

| Command | What it does |
| --- | --- |
| `burhan init [DIR] --type T --mode M --lens L` | Start a run: `card.md`, `novelty.md`, `claim.md`, `evidence.json`, `AGENTS.md`, and `lens.md`. The lens is `quranic` by default; `--lens none` turns it off |
| `burhan status` | Gates, freeze, verdicts, open assumptions, deviations, verification, next step |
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
| `burhan eval [--reason "..."] -- COMMAND` | Run the frozen evaluation. A second run needs a reason and becomes a deviation |
| `burhan amend FILE --reason "..."` | Unlock a frozen file and log deviation `D1`, `D2` ... |
| `burhan verdict ID pass\|fail [--evidence E1,E2]` | Record the outcome of a test on the card |
| `burhan evidence add ID --source file.json#key.path` | A number read from a JSON file inside the run folder. The entry keeps the file's hash and where it came from. When the file changes, the entry stops working until it is recorded again; a result edited after its evaluation is refused |
| `burhan evidence add ID --expr "100 * (1 - E1 / E2)"` | A number computed from other ledger entries. It may start with a minus sign. Numbers only, up to 500 characters |
| `burhan evidence add ID --const 3` | A number that was chosen: a seed count, a size, a limit. The claim says "constant" beside it |
| `burhan evidence show` | Every ledger entry with its current value |
| `burhan render` | Write `claim.rendered.md` with numbers filled in and a provenance table. A number that the evaluation did not measure carries a word beside it: `(constant)`, `(exploratory)`, `(from typed numbers)` |
| `burhan check [--strict-numbers]` | Run every machine check. Exit code 1 on any failure |
| `burhan verify pack` | Write `verification_request.md`, failed tests first |
| `burhan verify record --by NAME --result confirmed\|partly\|refuted [--independent]` | Record the verifier's outcome |
| `burhan stats compare --a 1,2,3 --b 2,3,4 [--paired] [--out FILE]` | Mean difference, bootstrap interval, permutation p, spread |
| `burhan stats holm --p 0.01,0.04` | Holm-adjusted p-values |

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
