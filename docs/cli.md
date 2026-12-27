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
| `burhan stats compare --a 1,2,3 --b 2,3,4 [--paired] [--out FILE]` | Mean difference, bootstrap interval, permutation p, spread |
| `burhan stats holm --p 0.01,0.04` | Holm-adjusted p-values |
| `burhan review request GATE [--note "..."]` | Ask a person to decide. GATE is `g1`, `g2`, `g3`, `pivot`, `park`, `returns`, `claim`, `human_explained`, `peer_reviewed` or `accepted`. `burhan check` fails until the decision is made |
| `burhan review approve GATE` / `reject GATE` | The decision. It needs a person at a terminal, a name, a reason of at least five words, and a code shown on the screen. It goes stale when its subject changes |
| `burhan review list` | Every decision, and what is still waiting |
| `burhan export [--out FILE]` | Write the run as one evidence statement, with its open limits ([format](evidence-v1.md)). Without `--out` it is printed |
| `burhan import FILE` | Store a handoff, a replay or another run's evaluation as reported material. It sets no verdict, no ledger entry and no status |
| `burhan receipt add FILE [--forge COMMAND]` | Check a ForgeKit receipt (the output of `forge verify --json`) and store the answer. Exit code 1 when it proves nothing |
| `burhan receipt list` | Every receipt, and whether it still counts |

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
