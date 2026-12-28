# Command reference

![Commands for planning, confirming, reporting, and verifying a full empirical research run.](../assets/diagrams/12-cli-command-lifecycle.webp)

`burhan status` always prints the next step. Every action is appended to `.burhan/log.jsonl`.
Each line there carries the hash of the line before it, and the last hash is kept in
`.burhan/state.json`. `burhan check` reports a line that was edited, removed, moved or cut off.
This makes the log tamper-evident, not tamper-proof: someone who rewrites the log and the state
together leaves no trace here.

Runs started by this version have `"schema": 3` in `.burhan/state.json`. Older runs still open. What
came with schema 3 is a warning in a run with schema 2, which version 0.2.0 wrote. In a run from before
that, everything a new run treats as an error is a warning, and its status stays at `claimed` until it
runs an evaluation that leaves a manifest.

| Command | What it does |
| --- | --- |
| `burhan init [DIR] --type T --mode M --lens L` | Start a run: `card.md`, `novelty.md`, `claim.md`, `evidence.json`, `AGENTS.md`, and `lens.md`. The lens is `quranic` by default; `--lens none` turns it off. A project that already has an `AGENTS.md` keeps it: the rules go to `AGENTS.burhan.md`, and one line is added that points there |
| `burhan status` | Rules file, gates, freeze, verdicts, what is stale, open assumptions, deviations, verification, next step |
| `burhan promote LEVEL` | Check the proof for a status level, record it, and write the Status line in `claim.md` |
| `burhan gate g1 --verdict new\|open\|variant\|known [--provisional] [--reason "..."]` | Novelty gate. Needs 10 different searches (3 in light mode), each with a date and the place searched. The same query twice counts once. `--provisional` says the coverage was limited, and the claim must then use that word. A lower `--min-searches` also needs `--provisional`. When a row's verdict says "known", `--verdict new` needs `--reason`, and the reason is recorded |
| `burhan gate g2 --scores N,S,G,M,F --by NAME [--standard "..."]` | Worth gate. Pass at 7 or more, no zero on novelty or significance. After more than five returns from G1 or G2 the run stops until a person records a decision |
| `burhan gate g3` | After the verification and before a status above `claimed`: all checks, a verifier's `confirmed`, a fresh search |
| `burhan assume add "..."` / `resolve ID --how measured\|sourced\|dropped --evidence "..." [--covers "..."]` / `list` | The assumptions log. `--how measured` needs `--covers`: the cases the measurement covered |
| `burhan source add URL` | Log a source you opened: a web address, `arXiv:2401.12345` or `doi:10.1000/182` |
| `burhan lens STATE --passage P --source "translation; tafsir" --action "..."` or `--skip REASON` | Record the lens line for a state. `--passage` takes `S:V`, `S:V-V` or a hadith collection and number; a verse that does not exist is refused. `--skip` takes a full sentence. `burhan lens stuck --at STATE ...` records a stuck point, which cannot be skipped. Turns the Quranic lens on if the run has none |
| `burhan adjust --at STATE --change "..." --step +10\|+20\|-10\|half\|jump [--before G] [--after G] [--why "..."]` | Record one small change to the approach, at any state; say in `--change` what changed. The number is a label for its size (10 is also written as 36°). A `jump` makes a stuck lens line required |
| `burhan seal FILE... [--reason TEXT]` | Move held-out data into the vault until the frozen evaluation. Records how long each file existed before sealing. After the freeze, new or changed data needs `--reason` and is a deviation. After an evaluation nothing can be sealed |
| `burhan unseal --restore FILE` | After an evaluation only: bring back the sealed copy of a file that a script changed or deleted. The file that was there is kept as `FILE.replaced` |
| `burhan dry -- COMMAND` | Rehearse the evaluation on development data. Sealed files are out of reach while it runs. It may differ from the evaluation command on the card only in data arguments: which file it reads or writes, or which split |
| `burhan freeze [--no-sealed REASON] [--no-dry REASON]` | Lock the card, the files it lists under "Frozen files" and the Python files in the run folder that those import. Full and validation runs need a clean rehearsal of those files as they stand |
| `burhan eval [--reason "..."] [-- COMMAND]` | Run the evaluation command frozen on the card. A command typed here must be the same one. A second run needs a reason and becomes a deviation |
| `burhan amend FILE --reason "..."` | Unlock a frozen file and log deviation `D1`, `D2` ... Every verdict is then stale until the evaluation has run again. An amend may reword a test, not remove it |
| `burhan verdict ID [pass\|fail] --evidence E1,E2` | Record the outcome of a test on the card, and print the numbers beside its words. At least one id must be a number from the latest evaluation. With a rule on the card, the tool gives the verdict and refuses a different one |
| `burhan verdict ID pass\|fail --manual "how"` | Math and review runs only: a verdict judged by hand. It is labelled, and cannot carry a status above `claimed` without an independent verifier's report |
| `burhan failures` | Write one line under "What failed" in `claim.md` for each failed test, and for each evaluation that was run again before every test was judged on it |
| `burhan evidence add ID --source file.json#key.path` | A number read from a JSON file inside the run folder. A key may hold dots itself. The entry keeps the file's hash and where it came from. When the file changes, the entry stops working until it is recorded again; a result edited after its evaluation is refused |
| `burhan evidence add ID --expr "100 * (1 - E1 / E2)"` | A number computed from other ledger entries. It may start with a minus sign. Numbers only, up to 500 characters. A number typed into it is named beside the result |
| `burhan evidence add ID --const 3` | A number that was chosen: a seed count, a size, a limit. The claim says "constant" beside it |
| `burhan evidence show` | Every ledger entry with its current value |
| `burhan render` | Write `claim.rendered.md` with numbers filled in and a provenance table. When the claim or a number changes, `burhan check` asks for it again. A number that the evaluation did not measure carries a word beside it: `(constant)`, `(exploratory)`, `(from typed numbers)` |
| `burhan check [--strict-numbers] [--unless-draft] [--without-data]` | Run every machine check. Exit code 1 on any failure. `--unless-draft` says nothing while the claim is a draft, for git hooks. `--without-data` is for CI: a sealed file that is not in the checkout is a warning, and the output says that it was not checked |
| `burhan verify pack` | Write `verification_request.md`: a fired kill test and failed tests first, then the verdicts to compare with their numbers, deviations, what changed since the freeze, how each assumption was resolved, and earlier verifications |
| `burhan verify record --by NAME --result confirmed\|partly\|refuted [--independent] [--report FILE]` | Record the verifier's outcome. `--independent` needs the report, a file in the run folder; its hash is stored |
| `burhan hypothesis add "..." [--keep-both REASON]` | Record a hypothesis as `H1`, `H2` ... One that is close to a recorded one is refused until you say why both are needed |
| `burhan hypothesis retire H1 --reason "..."` | Set a hypothesis aside. It stays on record |
| `burhan link FROM RELATION TO [--remove --reason "..."]` | Link a test, an assumption, a source or a hypothesis to a hypothesis, like `burhan link S1 tests H1` |
| `burhan graph [--mermaid \| --json]` | Every hypothesis, how it stands and why, with its tests, numbers, assumptions and sources |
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
| `burhan child start "QUESTION" [--for ID] [--why "..."] [--type T] [--keep-both REASON]` | Give a stuck part its own run in `child_runs/Q1`. `--for` names the test, assumption or hypothesis it is for. See [Child runs](#child-runs) |
| `burhan child close Q1` | End a child with what it found: answered or refuted. Its statement is stored as reported material |
| `burhan child park Q1 --reason "..."` | End a child without an answer. The claim must list it under Open |
| `burhan child list` | The children of this run, how each ended, and the limits |
| `burhan child limits [--depth N] [--questions N] [--hours H] [--reason "..."]` | Set the limits for the whole tree, in the root run. Raising one while the work is under way needs a reason and is a deviation |
| `burhan checkpoint [--note "..."] [--list]` | Save the run's own files, or show every checkpoint and whether it can be used. See [Checkpoints](#checkpoints-and-recovery) |
| `burhan restore CP1` | Put the files of a checkpoint back. What the run did since stays on record |
| `burhan recover` | After a command was killed: what happened, what was half written, what is safe to do next |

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
files, the sealed files, the log and every file that changed while it ran, the Python version, the
platform, the exit code and the times. The hash of the manifest is kept in the state.

The kit sees that a file changed while the evaluation ran. It does not see who changed it. When no
frozen file and no part of the command holds the file's name, `burhan eval` says so, a number read from
it is labelled in the claim, and `burhan check` warns. A script that builds the name in code gets the same
warning. `.md` files are not searched, because they write nothing.

`burhan freeze` follows the imports of a frozen Python file through the run folder and freezes what it finds.
It cannot follow a module that is loaded by a name made in code, or a script that another program starts.
So `burhan eval` also records every code or settings file in the run folder that is not frozen and that
changed or appeared since the freeze, and the verifier is told.

When neither the command nor a frozen file names the sealed data or its folder, or the same command ran
cleanly in the rehearsal, nothing shows that the evaluation read the data. `burhan freeze`, `burhan check`
and the verification request say so.

An evaluation that finished and is run again before every test was judged on it stays on record as "never
judged", with the tests it left open. The deviation, "What failed" and the request name it.

Every evaluation is also counted in `.burhan/vault`, which git does not hold. When an older `.burhan` is put
back, for example by `git stash`, each command stops and says which evaluation is missing, until the newer
state is back. A fresh clone has no such count, and neither has a folder whose vault was deleted.

A test on the card may end with a rule on ledger ids, such as `{pass if E3 >= 10}`. It may use
`<`, `<=`, `>`, `>=`, `==` and `and`. The rule says when the test passes, for a kill test too.
The rule freezes the threshold. It does not freeze what `E3` means, so say that in the test.

## Stale records

A verdict stores the hashes of what it rests on: the frozen tests and files, the evaluation, and
the ledger entries it cites with their values and source files. A verification also stores the
claim text. When one of them changes, the record is stale: `burhan check`, `burhan status` and
`burhan gate g3` name it and say what changed. Judging the test again replaces the record. The old
one stays under `history` in the state.

Only `confirmed` lifts a status above `claimed`. After `partly` or `refuted` the claim as it stands is not
lifted by asking another verifier: its text has to change, and the new text has to be verified. After
`refuted` it also goes back to `draft`. `burhan status` and the next request list every earlier answer.

## Status levels

`burhan promote LEVEL` writes the Status line. A status typed by hand without its record is an
error, and so is a status line that is missing or cannot be read. A lower level or `draft` may
always be typed. `burhan check` tests the proof again each time.

| Level | What it needs |
| --- | --- |
| `claimed` | Every check below |
| `machine_checked`, `independently_checked` | Also an evaluation that finished with exit code 0, an independent verification that says `confirmed` and whose report is in the run folder, and gate G3 in a full or light run. A run with no evaluation command needs the verification and the gate only |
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
- The vault has its own `.gitignore`, so sealed data does not reach a repository through it. Until the
  evaluation it holds the only copy in the folder. Keep your own copy somewhere else.
- `git clean -fdx`, `git stash -a` and a `find` that deletes can take the vault along. The agent hook refuses
  them and names a way to leave `.burhan` out. Nothing stops them in your own terminal.
- A copy can lose the permissions of the vault. `burhan seal` with the same file closes it again. On a drive
  that ignores permissions sealing works, and it says that they protect nothing there.
- A checkout without the held-out data, as in CI, passes with `burhan check --without-data`. Only a file that
  is missing becomes a warning. A changed file or a damaged vault copy is still an error.
- To stop a run and take the data back without an evaluation, a person can unpack the copy with
  `gzip -dc .burhan/vault/HASH.gz > FILE`. The hash is in the note.

Runs from before version 0.2 keep their sealed files in place, as before.

## Child runs

When one part of a run stays stuck, ask that part as a question of its own. `burhan child start` makes a
full run for it in `child_runs/Q1`, inside the folder of the parent. The child has its own card, sealed
data, evaluation and claim. It is a light run, or a pilot under a pilot. A child can have children.

The limits cover the whole tree and are kept in the root run:

| Limit | At the start | What it counts |
| --- | --- | --- |
| `--depth` | 3 | levels of children below the root |
| `--questions` | 8 | every child question ever started. Deleting a child does not free a place |
| `--hours` | none | hours from the start of the first child. A child gets half of the time that is left when it starts |

At a limit no new child starts. Three ways are left: answer with what is known, weaken the claim, or park
the question. A child that ends after its time is up is logged as a deviation. A raised limit does not
move the end of a child that was already started.

The times are what the clock of this machine showed when a command ran. They do not show how long anybody
worked. The kit notices a clock that went back behind the last start. It does not notice other changes to
the clock.

A question that is close to one already asked anywhere in the tree is refused, by the same comparison as
for [hypotheses](#close-hypotheses). An opposite question, or one that differs in a number or a name, is
allowed. `--keep-both` records why a close one is needed too.

### How a child ends

| Outcome | When |
| --- | --- |
| answered | `burhan check` passes there and its claim is at least `claimed` |
| refuted | A kill test fired there, and its verdict is current |
| parked | `burhan child park`, with a reason. A parked question can still be closed later |

`close` works out which of the first two it is. Nobody chooses it. When a person was asked in the child's
run (`burhan review request park`), or the run asks a person at every gate, `park` waits for that decision.

### What the parent may make of it

- The statement of the child is stored in the parent with the standing `reported`. No verdict, assumption
  or hypothesis changes. The parent runs its own test again.
- With an open child the claim stays a draft. A parked child must be listed under Open. A refuted one must
  be named in the claim.
- `Q1` may stand under Inference, Conjecture or Open. Under Claim, Established or Measured it is an error.
- An assumption may be resolved as `sourced` with `Q1` as its evidence, when `Q1` was started for it and
  was answered. Not as `measured`.
- Files in `child_runs/` are in no snapshot, output list or manifest of the parent. A ledger entry, a frozen
  file or a verifier's report that points there is an error.
- When the child changes after it ended, the parent has to close it again.
- Data that one run of the tree has opened is not unseen for another. `burhan check` compares the hashes of
  the sealed files, so a copy with one byte changed is not noticed.

The kit cannot see a script that got a number from a child in some other way. The verifier has to look.

With a lens, a child does not repeat the opening lines of the root. A run writes its `stuck` line before it
starts its first child, and a child does the same before it starts one.

## Checkpoints and recovery

`burhan checkpoint` makes a folder `.burhan/checkpoints/CP1` with plain copies of the state, the log, the
card, the claim, the ledger, the lens and novelty notes, and the frozen files up to 2 MB each.
`manifest.json` there holds the hash of every copy. It also lists every other file of the run with its size
and hash. Sealed data is never copied.

`burhan freeze` and `burhan eval` make one first, when a saved file has changed since the last. These
hash at most 50 MB of the files they only list. For the example run a checkpoint takes 14 KB, plus about
125 bytes for each listed file. Nothing deletes old ones.

`burhan restore CP1` checks every hash, saves the files as they are now, and then puts the card, the claim,
the ledger, the notes and the frozen files back. The output names the checkpoint that undoes it. A file that
did not exist at the time of the checkpoint stays.

Restoring does not turn back what the run did:

- The state and the log are not put back. Their copies are there to be read. Evaluations, verdicts,
  deviations, reviews, verifications, children and the opening of the sealed data all stay.
- The log gets a `restored` line. A verdict or a verification that no longer fits is stale.
- A frozen file that changes this way is a deviation, as with `burhan amend`. The evaluation has to run
  again, and a test on the frozen card cannot disappear.
- Nothing is restored while an evaluation or a rehearsal runs, when a copy or the log was changed, or when
  the log no longer begins with the lines the checkpoint saved.

`burhan check` also reports an older state that was copied back by hand, as long as a later checkpoint or
evaluation file is still in `.burhan`. Someone who removes those too leaves no trace here.

After a crash or a kill, run `burhan recover`. It says what happened, what was half written and what is
safe to do next. A killed evaluation stays on record as `interrupted`. A command that was killed between
writing the state and writing the log is named, and a line in the log says so.

## Hypotheses and the graph

This part is optional. A run that records no hypothesis is checked as before.

Record each hypothesis and link its tests before the evaluation:

```bash
burhan hypothesis add "B has a lower error than A on held-out data"
burhan link S1 tests H1
burhan link K1 tests H1
burhan graph
```

These links are typed by you. Any other pair is refused.

| Link | From | To |
| --- | --- | --- |
| `tests` | a test on the card | a hypothesis |
| `assumes` | a hypothesis | an assumption, `A1` |
| `informs` | a source you logged, by its URL | a hypothesis |
| `refines`, `replaces`, `competes_with` | a hypothesis | a hypothesis |

`refines` and `replaces` may not go round in a circle. A hypothesis must be retired before another
one replaces it. Three more links are read from the run and cannot be typed: a ledger id `measures` a
test (from the verdict), a ledger id is `computed_from` another, and the claim `rests_on` a test
(from `[tests: S1]`).

How a hypothesis stands is worked out from its tests each time. It is never typed or stored.

| Standing | When |
| --- | --- |
| refuted | A linked kill test fired |
| stale | A verdict it needs is out of date |
| open | A linked test has no verdict, or none of its tests can speak for it |
| mixed | Every test is judged and no kill test fired, but another test failed |
| supported | Every test passed, and at least one is a success test or a prediction |

A kill test that did not fire, and a must-not-move test that held, do not support a hypothesis. They
only leave it alive. Only a kill test refutes: a failed success test means the effect did not reach
its threshold.

A test linked after the evaluation has run can count against a hypothesis and never for it,
because the result could already be known. After the evaluation no `tests` link can be removed.

Once a hypothesis is recorded, `burhan check` also reports:

- a test on the frozen card that is linked to no hypothesis. A fired kill test that nobody linked
  would otherwise leave its hypothesis looking supported;
- a claim that rests on a test of a refuted or retired hypothesis. The test may still carry the claim
  if it was also linked, before the evaluation, to a hypothesis that stands;
- a hypothesis named by its id under Claim or Measured that has no test;
- a link to something that is no longer there, and a circle.

In `--json`, node ids carry their kind, such as `test:S1` and `evidence:E1`, because a ledger id may be
the same word as a test id.

### Close hypotheses

`burhan hypothesis add` compares the new text with every recorded one, retired ones too. It compares
content words, so it knows English word forms only. When 65% or more of the words are shared and nothing
below applies, the two are called close. It does not refuse, and says what it saw, when:

- one says the opposite: "raises" and "lowers", "more" and "fewer", "helps" and "does not help";
- the sides are swapped: "A beats B" and "B beats A". "A is faster than B" and "B is slower than A" are close;
- a number, a unit or a name differs, or one word or phrase stands in the place of another.

When fewer words are shared, but at least 40%, it shows the nearest one and leaves the decision to you.

The check was measured on 140 pairs of sentences in `tests/test_graph.py`. One half was used to set it up.
These are the results of a single run on the other half, 10 pairs of each kind:

| What it said | Precision | Recall |
| --- | --- | --- |
| close | 15 of 15 | 15 of 20 |
| close, near duplicates only | | 10 of 10 |
| close, paraphrases only | | 5 of 10 |
| opposite | 10 of 10 | 10 of 10 |
| sides swapped | 9 of 10 | 9 of 10 |
| another number or unit | 10 of 10 | 10 of 10 |

None of the 50 pairs that differ was called close: 10 each of opposite, swapped, another number, same topic
with another claim, and unrelated. Read this with care:

- **It misses half of the paraphrases.** "Pair programming slows delivery" and "Teams that program in pairs
  take longer to ship" are not caught. One of the five misses was wrongly called swapped.
- The same author wrote the pairs and the rules, and the sentences are short. Expect worse results on
  your own. Long hypotheses in one project share many words, so some will be refused without need.
- 0 of 50 still allows a true rate of false alarms of about 6%.
- A synonym in the place of one word ("errors" and "mistakes") is reported as a difference, not as a duplicate.
- One swapped pair was named by its names instead. That error was corrected after the run.

To catch more paraphrases, install the `model2vec` package and set `BURHAN_MODEL2VEC` to a local folder
that holds one of its models. It is used only when too few words are shared, and all the guards above
still apply. The kit downloads nothing: a value that is not a folder is refused with a message, and the words alone
are compared. With one small public model, the same held-out half gave precision 17 of 17 and recall 17 of 20, with
7 of 10 paraphrases. The cut-off was set for that model, so another model may need a different one.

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
JSON files inside the run folder; the path after `#` uses dots, with numbers for list positions. It must
lead to one number or to true/false. `null`, text, a list and an object are refused.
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

An entry that a constant went into says `(uses constant C1)`. An expression with a number typed into it
says `(uses the typed number 9.0)`. 0, 1, 2, 100 and an exponent only scale or compare, so they are not
named, and a typed baseline of exactly 1, 2 or 100 does not show. An entry with a typed number or a constant passes
a test on its own only when the problem card names that number. So a conversion such as `E1 / 1000` needs
the 1000 on the card, or a script that writes the value in the unit you want.

In `claim.md`, write `{{E1}}` or give a Python format: `{{E1:.2f}}`, `{{E3:.1f}}`. `burhan check` warns
when a number under Claim or Measured carries one of the words above.

### Numbers typed in the claim

Every typed number in the claim is an error: counts (`95 out of 100`), units (`400ms`, `3.2x`, `x10`),
ranges, numbers in code spans, and numbers written against a word for a result (`ACC93.4`, `gain-25`). A
result goes in with `--source`, a chosen number with `--const`.

Left alone:

- ids such as S1, E3 or D1, ISO dates, link targets, list numbers, and the number of a heading, as in "Claim 2"
- names such as `v2.3`, `ResNet-50`, `SHA256` or `CI95`, and file names
- `[1]` and `[2]` when the text counts from 1, or when a line `[2]:` says what it points at
- the year of a citation: `Smith et al., 2023`, `(Smith, 2023)`, `[Smith 2023]`, `Smith 2023 shows`

Still missed:

- numbers written as words, because "one" and "two" are mostly ordinary prose
- digits against a word the tool does not know as a result: `MMLU83.2`, `N100`, `Model X2`
- one digit against such a word, or a whole number after `_`: `gain-5`, `acc_95`. These are mostly names
- `x2` in a text that also has `x0` or `x1`, unless a word such as "faster" follows
- `#95`, and a small number at the end of the title: `# Accuracy 5`
- a count between 1500 and 2099 that is set like the year of a citation: `Baseline, 2000, seeds`

Flagged although it may be no result: a year in a sentence (`in 2023`, `the Smith 2023 method`), a version after
a space (`Python 3.11`), `recall@10`, a lone `x2`. Write `(Smith, 2023)`, `python3.11`, `x_2`, or put the number in with
`--const`.

In a run with schema 2, what only the newer rule finds is a warning. In runs from before version 0.2 only
decimals and percentages are errors, and `--strict-numbers` turns the rest on.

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
key and sha256. The file must not replace anything `burhan stats` did not write, in a run or outside
one. Inside a run its inputs
must be files in the run folder, and its hash is recorded in the run state.

## What `burhan check` checks

Log chain and evaluation manifests unchanged. Gates passed (unless a pilot). Card frozen. Frozen
files unchanged, or amended with a logged deviation and evaluated again. Sealed files unchanged.
A verdict for every test, and none of them stale. Claim has one readable status line and every
required section. "What failed" holds exactly the lines `burhan failures` writes. A warning for each
verdict that no rule decided, with its numbers and the test's words, and for a kill test that failed. Every statement
under Claim and Measured ends with the tests it rests on, like `[tests: S1, K1]`, and none of
those is unknown, failed, missing or stale. No text above the first section or directly under Layers, except
the status line, comments and images, and no section that the claim template does not have. No typed
numbers, and a warning for a number under Claim or Measured that was not simply measured. Every placeholder
resolves, and no `{{` is left over. The word "provisional" when G1 was provisional, and no more than
five returns from G1 or G2 without a person's decision. With recorded hypotheses: the checks under
"Hypotheses and the graph". Open assumptions listed under Conjecture or Open. Every
deviation id reported. Every cited arXiv number and DOI, and every
cited link logged as opened, in full and outside comments. Status recorded by `burhan promote`,
with its proof still in place. No evaluation that ran here is missing from the state. With a lens: a recorded lens line (or written skip) for the root question
(S0 or S1), for each gate, and for a stuck point when a test failed or a `jump` was made. `burhan gate g1`, `g2` and
`g3` each need their own line first.

## Run folder

![Run files grouped into the plan and rules, evidence and claim, and CLI state and audit records.](../assets/diagrams/11-run-folder-architecture.webp)
