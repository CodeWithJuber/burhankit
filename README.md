# Burhan

[![CI](https://github.com/CodeWithJuber/burhankit/actions/workflows/ci.yml/badge.svg)](https://github.com/CodeWithJuber/burhankit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![Version 0.2.0](https://img.shields.io/badge/version-0.2.0-teal.svg)](src/burhan/__init__.py)

**A research kit for AI agents that will not claim what it has not proved.**

Burhan (بُرْهَان) means proof. The name comes from a challenge in the Quran,
[2:111](https://quran.com/2:111): "Produce your evidence, if you are telling the truth"
(Abdel Haleem's translation). That one line is the whole design.

AI agents are fast at research and unreliable at reporting it. They state numbers nobody
measured, turn assumptions into facts, grade their own work and call it verified. Burhan is a
method plus the tooling that enforces it, for any kind of research: experiments, data
analysis, engineering benchmarks, mathematics, literature reviews.

![Burhan. Evidence before claims. A research kit for AI agents.](assets/social-preview.png)

[Browse all diagrams and social cards](assets/README.md).

## Architecture

One method, three layers. The method is the same everywhere; only the enforcement changes
with the host.

![The research rules guide the agent, the CLI and Claude Code plugin update the run folder, and CI and an independent verifier use its records.](assets/diagrams/01-architecture.webp)

<details>
<summary>Mermaid source</summary>

```mermaid
flowchart TB
    Person["Person / researcher"]
    Agent["Any agent or chat AI<br/>Claude Code, Codex, Cursor, Gemini,<br/>ChatGPT, Claude chat, Copilot"]
    CLI["burhan CLI<br/>Python 3.11+, stdlib only<br/>init, gate, seal, dry, freeze, eval,<br/>evidence, verdict, check, verify"]
    Run["Run folder<br/>card.md, novelty.md, claim.md<br/>evidence.json, .burhan/state.json<br/>.burhan/log.jsonl"]
    Plugin["Claude Code plugin<br/>7 skills, 5 agents, 3 hooks"]
    Rules["AGENTS.md rules file<br/>23 rules, in every run"]
    Git["Git + CI<br/>pre-commit hook, burhan check"]
    Verifier["Independent verifier<br/>separate context or person<br/>failures first"]

    Person --> Agent
    Agent --> CLI
    Agent --> Plugin
    CLI --> Run
    Plugin --> Run
    Rules --> Agent
    Run --> Git
    Run --> Verifier
    Verifier --> Run
```

</details>

| Layer | What it is | Where it lives |
| --- | --- | --- |
| Method | The Universal Research Algorithm v2.4: 11 states, 3 gates, 23 rules | [docs/algorithm.md](docs/algorithm.md), [docs/rules.md](docs/rules.md) |
| CLI | `burhan` — one small Python tool, standard library only. No model, no network, no account | `src/burhan/` |
| Run folder | Every state writes a file, so a new agent can resume from the files alone. If it is not in the files, it did not happen | `card.md`, `novelty.md`, `claim.md`, `evidence.json`, `.burhan/` |
| Plugin | Skills, agents and hooks for Claude Code | `skills/`, `agents/`, `hooks/` |
| Rules file | The 23 rules as plain text, dropped into every run | `src/burhan/templates/AGENTS.md` |
| Enforcement | Hooks block accidents in Claude Code; `burhan check` catches them everywhere else; the independent verifier is the real defence | `hooks/hooks.json`, `hooks/git/pre-commit` |

## The research flow — URA v2.4

![Full URA v2.4 flowchart showing both research loops, the five-return stop, per-piece exit conditions, independent review, the final claim gate, and the Q Lens band that opens every state and every stuck point.](assets/diagrams/02-research-flow.webp)

<details>
<summary>Mermaid source</summary>

```mermaid
flowchart TD
    Frame["S0 Frame and S1 Map"] --> G1{"G1 · New or open?"}
    G1 -->|Yes| G2{"G2 · At least 7/10, with novelty and significance both positive?"}
    G1 -->|No| Limit{"Fifth return?"}
    G2 -->|No| Limit
    Limit -->|No| Frame
    Limit -->|Yes| Stop(["Report the best candidates and stop"])
    G2 -->|Yes| Prep["S2 Critique, S3 Split, S4 Diverge"]
    Prep --> Test["S5 Ladder and S6 Test"]
    Test --> Gap{"Gap closed?"}
    Gap -->|Yes| Pieces{"More pieces?"}
    Gap -->|No| Budget{"Kill test fired or budget spent?"}
    Budget -->|Yes| Record["Record the failure or limit"]
    Record --> Pieces
    Budget -->|No| Adjust["Diagnose one failure class and adjust one dimension"]
    Adjust --> Repeat{"Same class twice or steps exhausted?"}
    Repeat -->|Yes| Recurse["Research the stuck part with half the budget"]
    Repeat -->|No| Test
    Recurse --> Test
    Pieces -->|Yes| Test
    Pieces -->|No| Whole["S7 Combine and test the whole"]
    Whole --> Verify["S8 Independent verification"]
    Verify --> G3{"G3 · Fresh search, sufficient evidence and review?"}
    G3 -->|No| Revise["Hold or revise the claim"]
    Revise --> Verify
    G3 -->|Yes| Claim["S9 Write the bounded claim, failures first"]
    Claim --> End(["S10 Hand off the run files"])
```

</details>

Two loops matter. The outer loop is the problem-choice loop: S0, S1, G1, G2 repeat
until both gates pass, or after 5 returns the run reports the best candidates and stops.
The inner loop is the test loop: S5 Ladder (plain idea, first maths, fit to data, theory
or proof, algorithm), S6 Test (a rehearsal on development data, then the frozen evaluation, once, on sealed data), then Diagnose
(name one failure class), Adjust (change one thing by a signed step: +10, +20, reverse
-10, halve), and Recurse (the stuck part becomes a new run with half the budget) if the
same failure class appears twice or the steps run out.

## The algorithm in brief

| Stage | Question it opens with | Writes |
| --- | --- | --- |
| S0 Frame | Why this problem? | `card.md` — question, gap measure, strongest baseline, tests |
| S1 Map | Who already knows? | `novelty.md` — past attempts, similar solved cases |
| G1 Novelty | Unknown, or only unknown to me? | Gate record — at least 10 logged searches |
| G2 Worth | Is this the best use of the effort? | Gate record — critic scores novelty, significance, generality, mechanism, feasibility, 0-2 each; pass needs 7+, no zero on novelty or significance |
| S2 Critique | Is this view held only because it was inherited? | Assumptions — each premise tagged FACT, CONVENTION or GUESS |
| S3 Split | Right material, right order? | Piece list, cheapest decisive test first |
| S4 Diverge | Where is this already solved? | Candidate list, several different approaches per piece |
| S5 Ladder | Is every step written? | Ladder record — plain idea to algorithm |
| S6 Test | Have I looked again, and again? | Verdicts, ledger — success, kill and must-not-move tests |
| D / A / R | Diagnose, Adjust, Recurse | Failure ledger, attempt log, recursion tree |
| S7 Combine | — | Results for the assembled whole |
| S8 Verify | Did I check this report before believing it? | Verifier report — 8 checks: clean rerun, independent replication, robustness, leakage, rival explanations, scope, statement fidelity, human understanding |
| G3 Before the claim | Where is the proof? | Gate record — fresh search, evidence at the G2 standard, verification recorded |
| S9 Claim | Am I claiming more than I know? | `claim.md` — failures first, bounded claim, layers, given-not-learned |
| S10 Hand off | Have I returned the trust? | The run folder, resumable by a new agent |

Full algorithm, with the adjust-by-signed-steps procedure and the eight verify checks:
[docs/algorithm.md](docs/algorithm.md). The 23 rules: [docs/rules.md](docs/rules.md).

## What it enforces

| The failure | What Burhan does about it |
| --- | --- |
| A number that was never measured | Numbers reach a claim only through a ledger that reads them from result files. Typed numbers fail the check |
| A test written after the result | The problem card and the evaluation are frozen and hashed first |
| Peeking at test data | Held-out data moves into a vault until the frozen evaluation, which runs once. A hook blocks the agent from opening the vault. This stops accidents and shortcuts, not someone with a shell who means to |
| An assumption that became a fact | Assumptions are logged. An unresolved one caps the claim at conjecture |
| A failed test argued away | Failed tests are reported first, by id. A fired kill test stands |
| Self-graded work | Status cannot rise above `claimed` without an independent verifier, who gets the failures first |
| A verdict that outlived its evidence | A verdict and a verification go stale when the result, the frozen files or the claim change, and the check fails until they are done again |
| A status typed by hand | `burhan promote` checks the proof of a level. The top levels need a person's recorded approval |
| The same idea tested twice under two names | Hypotheses are recorded and linked to their tests. A close one is refused until you say why both are needed |
| An invented reference | Every cited link must be logged as opened |
| "It is new" with no search | A novelty gate needs logged searches, and repeats before the claim |

Twenty-two rules in all: [docs/rules.md](docs/rules.md). The method behind them:
[docs/algorithm.md](docs/algorithm.md). How each rule was earned from a real mistake:
[docs/lessons.md](docs/lessons.md).

## What is in the kit

- **`burhan` CLI**: one small Python tool, standard library only (Python 3.11 or newer). Works with any agent or none.
- **Claude Code plugin**: skills (`/burhan:start`, `gate`, `test`, `claim`, `verify`, `status`),
  five agents (verifier, critic, librarian, generator, lens reader) and three hooks.
- **`AGENTS.md` rules file**: dropped into every run, read by any agent that supports it.
- **Templates**: problem card, novelty log, claim, lens log.
- **Small-sample statistics**: t and bootstrap intervals, permutation and McNemar tests, Wilson
  interval, an interval over seeds and items, Holm correction.
- **A worked example** that passes its own checks, including a guard test that failed.

## Quick start

```bash
pipx install git+https://github.com/CodeWithJuber/burhankit     # or: pip install git+https://...
# or run it straight from a checkout: python3 burhankit/scripts/burhan

mkdir my-study && cd my-study
burhan init --type empirical        # also: analysis, build, math, review
burhan status                       # always says what comes next
```

A run, start to finish:

```bash
# 1. Frame the problem in card.md. Log each prior-work search in novelty.md.
burhan gate g1 --verdict open --provisional         # is it new?
burhan gate g2 --scores 1,2,1,2,2 --by critic       # is it worth it?

# 2. Build on development data. Log what you take for granted.
burhan assume add "the two groups were sampled the same way"

# 3. Write the tests on the card BEFORE any held-out result. Then lock everything.
#    The card also holds the one evaluation command, here: python evaluate.py
burhan hypothesis add "the new method has a lower error"    # optional
burhan link S1 tests H1
burhan seal data/heldout.json
burhan dry -- python evaluate.py data/dev.json      # rehearse on development data
burhan freeze

# 4. Open the held-out data once, through the frozen evaluation.
burhan eval                                         # runs the command on the card
burhan evidence add E1 --source results.json#model.error
burhan evidence add E2 --source results.json#baseline.error
burhan evidence add E3 --expr "100 * (1 - E1 / E2)"
burhan verdict S1 pass --evidence E3
burhan verdict M1 fail --evidence E4               # a failure is a result

# 5. Write claim.md with {{E3:.1f}} placeholders. End each statement with [tests: S1].
burhan failures                                     # writes the failed tests first
burhan check                                        # every machine-checkable rule
burhan promote claimed                              # writes the status, once it is earned
burhan render                                       # claim.rendered.md with provenance

# 6. Independent verification, then the last gate.
burhan verify pack
burhan verify record --by verifier --result confirmed --independent --report report.md
burhan promote machine_checked
burhan gate g3
```

## Use it anywhere — any agent, any chat AI, no agent

Burhan is not locked to one host. The method is plain text, the skills are independent
Agent Skills, and the CLI is one small Python tool. Pick the host you already use.

### 1. Chat AI — ChatGPT, Claude, Gemini, Copilot (no install)

No plugin, no CLI, no account needed. Paste this into a new chat, then ask your question:

```
Follow the Burhan research method for this whole chat.
1. Before answering, write the problem in plain words, the strongest
   baseline, and the tests that would settle it.
2. Search or recall prior work first. If it is already known, say so
   and stop claiming novelty.
3. Never state a number you did not measure, compute, or read in a
   source you opened. Say where every number came from.
4. Label every statement: measured, established, inference,
   conjecture, or open.
5. Report failures and limits first, before any success.
6. Never grade your own work. End with what would prove you wrong.
```

Then work in the chat the same way: frame the problem, map prior work, test, report
failures first, bound the claim. For a full run, paste the rules file
(`src/burhan/templates/AGENTS.md` in this repo) or the 23 rules in
[docs/rules.md](docs/rules.md) into the chat as context.

Honest limit: in a chat there are no hooks and no sealed data. The method is followed
by instruction, not enforced by code. For enforced runs, use the CLI below and run
`burhan check` on the run folder.

### 2. Coding agents — Claude Code, Codex, Cursor, Gemini CLI

**Claude Code.** Install the plugin:

```
/plugin marketplace add CodeWithJuber/burhankit
/plugin install burhan@burhankit
```

Then `/burhan:start` in a project folder. The hooks then do three things without being asked:
tell the agent the state of the run at session start, block it from reading sealed data or
editing frozen files, and stop it from ending a turn on a claim that fails its checks.

**Any other agent** (Codex, Cursor, Gemini CLI and others). `burhan init` writes `AGENTS.md`
into the run folder with the rules and the loop. Install the CLI so the agent can call it:

```bash
pipx install git+https://github.com/CodeWithJuber/burhankit
```

### 3. Independent skills — use Burhan without any one agent

The skills in `skills/` are independent Agent Skills in plain Markdown
(`start`, `gate`, `test`, `claim`, `verify`, `status`, `research`). Copy a skill
folder into any host that reads Agent Skills, or paste its `SKILL.md` into any
agent as instructions. The agent prompts in `agents/` (verifier, critic,
librarian, generator, lens reader) are plain Markdown too, and can be pasted
into any system that supports sub-agents or roles. No Claude Code account is
needed for the method itself; the plugin only adds hooks and commands.

### 4. No agent

The CLI and the templates work for a person just as well. `burhan init`,
then follow `burhan status` — it always says what comes next.

**Git and CI.** `hooks/git/pre-commit` blocks a commit whose claim fails `burhan check`. In CI,
run `burhan check` in the run folder.

More: [docs/integrations.md](docs/integrations.md), [docs/cli.md](docs/cli.md).

## Worked example

[examples/median-of-means](examples/median-of-means) asks whether a robust estimator beats the
plain mean. Its success test passed, its kill test did not fire, and its must-not-move test
failed, so the claim opens with the failure. Every number in the claim is read from
`results.json` by the ledger. A separate agent verified it, and its report, with the problems that
remain, is in the folder. `burhan check` passes on it in CI.

## The lens

The method opens every step with a question about conduct: why this problem, who already
knows, where is the proof, am I claiming more than I know. A lens ties those questions to a
text the researcher holds to. The author's lens is the Quran, on by default in `burhan init`,
used under strict rules: text fetched from a canonical source and never quoted from memory,
reflection labelled as reflection, no "scientific miracle" claims, and the lens never decides
a test. A run can turn it off with `--lens none`; the gates and tests are identical either way. See [docs/lens.md](docs/lens.md).

## Honest limits

- The hooks are guard rails, not a sandbox. A determined agent can get around them. The
  independent verifier is the real defence.
- The checks catch untraced numbers, missing verdicts, unreported failures and unlogged
  sources. They cannot tell whether an inference is sound. That is the verifier's job, and
  the reader's.
- A novelty gate cannot prove novelty. It can only show how hard you looked.
- Verification by another AI agent is not peer review. The status ladder keeps them apart.
- The typed-number check finds digits, not number words such as "three times".
- The records show changes, but someone with a shell who rewrites the state and the log together leaves
  no trace.
- The limits on child runs (three levels, eight questions) are a choice, not a measured optimum.
- Version 0.2. The CLI is covered by tests on Linux, macOS and Windows, the plugin passes
  `claude plugin validate`, and the hooks were tested against the documented hook input. It has had
  little use in the wild yet.

## Contributing

A new rule needs three things: the mistake that earned it, the check that enforces it, and a
test. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. See [LICENSE](LICENSE).
