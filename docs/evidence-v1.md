# Evidence statements, version 1

An evidence statement is a small JSON file. It carries a question, what was tested, what came out and what is still open, from one tool to another. BurhanKit and Mizan Mind both read and write it.

The file is an [in-toto Statement v1](https://github.com/in-toto/attestation/blob/main/spec/v1/statement.md). Its `predicateType` is the address of this page. The statement is not signed. Anyone who can edit the file can edit what it says.

## What a statement does and does not show

- It shows what its author wrote, in a form a program can check.
- It does not show that the content is true.
- `burhan import` never makes it stronger. An imported file counts as `reported`, whatever it calls itself.

## The fields

```json
{
 "_type": "https://in-toto.io/Statement/v1",
 "subject": [{"name": "claim.md", "digest": {"sha256": "1a7dfdeaffeedac489287e85be5e9c049a2ff6470f55cf30260f55395ac1b159"}}],
 "predicateType": "https://github.com/CodeWithJuber/burhankit/blob/main/docs/evidence-v1.md",
 "predicate": {
  "producer": {"name": "burhankit", "version": "0.2.0"},
  "created": "2026-01-31T09:30:00Z",
  "kind": "evaluation",
  "standing": "observed",
  "question": "Does B beat A?",
  "claim": "B had 25% lower error than A.",
  "tests": [{"id": "S1", "text": "B error at least 10% below A", "verdict": "pass"}],
  "evidence": [{"id": "E1", "source": "results.json", "sha256": null, "locator": "a", "note": "value 2.0"}],
  "limits": ["One data set."],
  "data": {}
 }
}
```

Every field is required, and no other field is allowed. in-toto lets readers skip fields they do not know, unless the page of the predicate says otherwise. This page does: an unknown field is refused, so nothing in a file goes unread.

| Field | What it holds |
| --- | --- |
| `subject` | The files the statement is about, each with its sha256. At least one. |
| `producer` | The tool that wrote the file, and its version. |
| `created` | A UTC time, to the second. |
| `kind` | See the next table. |
| `standing` | How far the producer stands behind it: `reported`, `observed` or `verified`. |
| `question` | The question, in words. |
| `claim` | The answer, in words. It may be empty. |
| `tests` | Each test with an `id`, its `text`, and a `verdict`: `pass`, `fail` or `unknown`. |
| `evidence` | Each piece with an `id`, a `source`, a `sha256` or `null`, a `locator` or `null`, and a `note` or `null`. The locator says where in the source to look. |
| `limits` | What is open: failed tests, changes to the plan, assumptions, things nobody checked. |
| `data` | Anything else the producer wants to add. At most four levels deep, with `data` as the first. |

| Kind | Meaning |
| --- | --- |
| `handoff` | A question passed on to be tested. |
| `replay` | A research log that was read back in order. |
| `evaluation` | The result of an evaluation. |
| `receipt` | A record that a project's own tests ran. |
| `review` | A decision by a person. |

BurhanKit writes `evaluation`. Mizan Mind writes `handoff` and `replay`. The other two kinds are reserved.

## Who may use which standing

- `reported`: someone says so. This is the only standing for a handoff, a replay and a review, and the only one for any producer other than `burhankit`.
- `observed`: BurhanKit ran the evaluation and it finished cleanly.
- `verified`: also, a separate verifier confirmed the claim as it now stands, and `burhan check` found no problem. Only an evaluation can have it.

The name of the producer is only text in the file, so a false file can call itself `burhankit`. That is why a reader never relies on the standing of a file it was given.

## Limits on the file

- At most 1,000,000 bytes of UTF-8 JSON. `NaN`, `Infinity` and an object that repeats a key are refused.
- Text has at most 4000 characters and no control characters except tab and line end.
- At most 200 subjects, 200 tests, 500 pieces of evidence and 200 limits.
- Ids are unique in their list. So are the names of the subjects.
- A `source` is a web address or a file name below the producer's folder. `..`, `~`, a leading `/`, a drive letter and a backslash are refused.

A reader opens no file, visits no address and runs no command that a statement names.

## The files in `contracts/`

| File | Use |
| --- | --- |
| `evidence-v1.schema.json` | The format as JSON Schema, draft 2020-12. |
| `vectors/valid/`, `vectors/invalid/` | Examples that every checker must accept or refuse. |
| `SHA256SUMS` | The hash of each file. Run `sha256sum -c SHA256SUMS` in the folder. |

The folder is the same, byte for byte, in both repositories. Each repository has its own checker in plain Python, and its tests run every example through it. When `jsonschema` is installed, the tests also run them through the schema and expect the same answer.

A schema cannot say everything. Three rules are only in the checkers: the limit on the size of the file, strict reading of the JSON, and ids that are used twice with different content.

Change nothing in the format under the name `v1`. A new field or a new rule needs a version 2 with its own page.

## Hand a question from Mizan Mind to BurhanKit

In Mizan Mind, write a question record:

```json
{
 "question": "Is the second method more accurate on long inputs?",
 "claim": "It is.",
 "known": [{"note": "One earlier comparison, on short inputs.", "source": "https://example.org/paper", "locator": "table 2"}],
 "tests": ["Compare both on inputs nobody has used."],
 "limits": ["Long inputs are untested."]
}
```

Only `question` is required. In `known`, `note` and `source` are. Then:

```bash
python3 scripts/contract.py export question.json --kind handoff --out handoff.json
python3 scripts/contract.py export examples/research.json --kind replay --out replay.json
python3 scripts/contract.py check handoff.json
```

The export runs no test and looks up no source. Its tests are `unknown` in a handoff. In a replay they are what the log reported.

In BurhanKit:

```bash
burhan import handoff.json
```

The file is stored under `.burhan/imports/` with its hash, and written to the log. It adds no verdict, no ledger entry and no status. To use a number from it, measure it in your own run.

## Send a result on

```bash
burhan export --out result.json
```

The failed tests come first under `limits`, then missing verdicts, changes to the plan, open assumptions, and every problem and warning from `burhan check`. The command prints the hash of the file. Send that hash by another way if the reader must be able to see that nobody changed the file.

## ForgeKit receipts

A receipt from [ForgeKit](https://github.com/CodeWithJuber/forgekit) says that a project's own tests ran on a certain state of the code.

```bash
forge verify --json > ../receipt.json
burhan receipt add ../receipt.json
burhan receipt list
```

Run both at the top of the repository, and write the receipt outside it. A new file inside changes the code state that the receipt is about. Add the receipt right after you make it: any change in between makes ForgeKit call it stale, and so does another `burhan` command that writes to the run.

`burhan receipt add` asks `forge verify --claim` about the file and stores the answer. It is proof only when all of these hold:

- the verdict is `CONFIRMED`, the signature `VALID`, the tree `MATCHED` and the tests `PASS`;
- the run is inside a git repository, so the receipt can be tied to its code.

Every other answer is stored with its reason and proves nothing. The command then exits with 1.

The proof goes stale when the stored receipt changes, or when any file in the repository changes. Files that git ignores do not count, and neither do the run's own pages such as `card.md` and `claim.md`. A commit alone changes nothing. If `claim.md` names a stale receipt such as `RC1` under Claim, Established or Measured, that is a problem for `burhan check`.

A receipt shows that the tests passed. It does not show that they test the right thing. ForgeKit signs with a key on your machine, so a program that runs as you can sign too, or put something else in the place of `forge`. The list names the command that was used when it was not plain `forge`.

The signature does not cover the whole file. With ForgeKit 2.7.0, an edit to the number of tests or to the field `ok` went unnoticed in our trial, and an edit to the test status was caught. BurhanKit uses only the four values above. Do not quote other fields of a receipt as proved.

If `forge` is not installed, nothing is recorded. Install it with `npm install -g @codewithjuber/forgekit`, or name the command: `--forge 'npx --no-install forge'`. The command is started directly, never through a shell. `npx --no-install` finds ForgeKit only when the repository itself has it installed.

## Decisions by a person

```bash
burhan review request claim --note "ready to share"    # anyone, also an agent
burhan review approve claim                            # a person, in their own terminal
burhan review reject claim
burhan review list
```

| Gate | What an approval means |
| --- | --- |
| `g1` | The question is new enough to work on. |
| `g2` | The question is worth the work. |
| `g3` | The run is ready to end in a claim. |
| `pivot`, `park` | The proposed change or stop goes ahead. The request needs a `--note` that says what is proposed. |
| `returns` | The run may go back to problem choice up to five more times. |
| `claim` | Other people may be shown the claim as it stands. |
| `human_explained`, `peer_reviewed`, `accepted` | The claim may have that status. |

`approve` and `reject` work only when both input and output are a terminal. They show what is being decided, the tests and the exact files with their hashes. They ask for a name, a reason of at least five words, and a short code that appears only on the screen.

A decision covers the work as it was. When its subject changes, it no longer counts:

- For `g3`, `claim` and the three status levels, the subject is the words of the claim, the verdicts and the files behind them. The status line is not part of it. For `g3`, the search log also counts.
- For `g1` and `g2`, it is the question on the card and the record of the gate.
- For `pivot` and `park`, it is the proposal, and the card and claim it was made for.
- For `returns`, it is the current set of five.

These gates stop a run without being asked: `returns` after five returns, and each of the three status levels. The others stop it only after a request, until a person decides. To ask a person at every gate, start the run with `burhan init --review gates`. The kit cannot see a pivot or a park by itself, so those two always need a request.

**This is a guard against shortcuts, not proof of who decided.** A program that controls a pseudo-terminal can read the code and type like a person. A person can also give a false name. And anyone who can edit `.burhan/state.json` can write a decision into it. What the kit does is make a decision a separate act, tie it to exact files, and leave a trace in the log.
