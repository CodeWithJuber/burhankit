# Burhan

[![CI](https://github.com/CodeWithJuber/burhankit/actions/workflows/ci.yml/badge.svg)](https://github.com/CodeWithJuber/burhankit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![Version 0.2.1](https://img.shields.io/badge/version-0.2.1-teal.svg)](src/burhan/__init__.py)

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
| A number that was never measured | Numbers reach a claim only through a ledger that reads them from result files. Typed digits fail the check, and a number typed into an expression is named beside the result |
| A test written after the result | The problem card and the evaluation are frozen and hashed first |
| Peeking at test data | Held-out data moves into a vault until the frozen evaluation. A second evaluation needs a reason and is reported. A hook blocks the agent from opening the vault. This stops accidents and shortcuts, not someone with a shell who means to |
| An assumption that became a fact | Assumptions are logged. The claim must list each unresolved one under Conjecture or Open |
| A failed test argued away | Failed tests are reported first, by id. A fired kill test stands |
| Self-graded work | Status cannot rise above `claimed` without an independent verifier, who gets the failures first |
| A verdict that outlived its evidence | A verdict and a verification go stale when the result, the frozen files or the claim change, and the check fails until they are done again |
| A status typed by hand | `burhan promote` checks the proof of a level. The top levels need a person's recorded approval |
| The same idea tested twice under two names | Hypotheses are recorded and linked to their tests. A close one is refused until you say why both are needed |
| An invented reference | Every link, arXiv number and DOI in the claim must be logged as opened |
| A sentence that no check reads | The claim has fixed sections. Text above them, or in a section of your own, is refused |
| "It is new" with no search | A novelty gate needs logged searches, and repeats before the claim. "New" beside a search that says "known" needs a reason |

Twenty-three rules in all: [docs/rules.md](docs/rules.md). The method behind them:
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
```

Here is a whole run, small enough to paste into a terminal. It asks whether the median or the mean
comes closer to the true value when readings have spikes. The data are made up by a script, and the
searches and lens lines only show the form. In your own run, write what you really did.

```bash
mkdir my-study && cd my-study
burhan init --mode light            # fewer searches than a full run; --type is empirical unless you say otherwise

# 1. Is it new, and is it worth it? Log each search, the empty ones too.
#    The Quranic lens is on. Fetch and read each passage first. Then name what you read, and the one action it led to.
burhan lens S0 --passage 96:1-5 --source "the translation and tafsir you read" --action "ask who averages readings that have spikes"
cat >> novelty.md <<EOF
| 1 | $(date +%F) | a paper index | median or mean with outliers | example row | variant |
| 2 | $(date +%F) | a paper index | sensor readings with spikes | example row | open |
| 3 | $(date +%F) | the web | robust average benchmark | example row | nothing found |
EOF
burhan lens G1 --passage 12:76 --source "the translation and tafsir you read" --action "look for cases where the median is known to lose"
burhan gate g1 --verdict open
burhan lens G2 --passage 39:18 --source "the translation and tafsir you read" --action "keep the plain mean as the baseline"
burhan gate g2 --scores 1,2,1,2,2 --by "a critic, not you"

# 2. Make the data and the evaluation. Log what you take for granted.
mkdir data
cat > make_data.py <<'EOF'
import json, random
for name, seed in (("dev", 1), ("heldout", 2)):
    rng, sets = random.Random(seed), []
    for i in range(400):
        true, spiky = rng.uniform(0, 100), i % 2 == 0
        spike = [rng.choice((-50, 50)) if spiky and rng.random() < 0.1 else 0 for _ in range(15)]
        sets.append({"true": true, "spiky": spiky, "readings": [true + rng.gauss(0, 1) + s for s in spike]})
    with open(f"data/{name}.json", "w") as f:
        json.dump(sets, f)
EOF
python3 make_data.py
cat > evaluate.py <<'EOF'
import json, statistics, sys
data, out = sys.argv[1:]
with open(data) as f:
    sets = json.load(f)
def error(method, spiky):
    return statistics.mean(abs(method(s["readings"]) - s["true"]) for s in sets if s["spiky"] == spiky)
result = {name: {"mean": error(statistics.mean, spiky), "median": error(statistics.median, spiky)}
          for name, spiky in (("spiky", True), ("clean", False))}
with open(out, "w") as f:
    json.dump(result, f)
EOF
burhan assume add "real spikes are as rare as the made-up ones"

# 3. Write the plan BEFORE any held-out result. A test with a rule in braces is judged by the tool.
cat > card.md <<'EOF'
# Median or mean when readings have spikes
## Question
Is the median of a set of readings closer to the true value than the mean when some readings are spikes?
## In plain words
A few readings are far off. We ask which average is hurt less.
## Gap measure
The average distance from the true value, on held-out sets.
## Strongest baseline
The mean of the same readings.
## Hypothesis
The median ignores a few spikes, so its error is lower.
## Tests
E3 is how much lower the error of the median is on spiky sets, in percent. E6 is how much higher it is on clean sets.
- S1: the median has at least 30% lower error on spiky sets {pass if E3 >= 30}
- K1: we are wrong if the median is no better on spiky sets {pass if E3 > 0}
- M1: on clean sets the error of the median is at most 10% higher {pass if E6 <= 10}
## Data and seeds
make_data.py writes both files with fixed seeds. data/heldout.json is sealed.
## Frozen files
- evaluate.py
## Evaluation command
python3 evaluate.py data/heldout.json results.json
## Given, not learned
none
EOF
burhan hypothesis add "the median is closer than the mean when readings have spikes"    # optional
for t in S1 K1 M1; do burhan link $t tests H1; done
burhan seal data/heldout.json
burhan dry -- python3 evaluate.py data/dev.json dev_results.json    # rehearse on development data
burhan freeze

# 4. Open the held-out data once, through the frozen evaluation. Numbers go into the ledger, not into the text.
burhan eval                         # runs the command on the card
burhan evidence add E1 --source results.json#spiky.median
burhan evidence add E2 --source results.json#spiky.mean
burhan evidence add E3 --expr "100 * (1 - E1 / E2)"
burhan evidence add E4 --source results.json#clean.median
burhan evidence add E5 --source results.json#clean.mean
burhan evidence add E6 --expr "100 * (E4 / E5 - 1)"
burhan verdict S1
burhan verdict K1
burhan verdict M1                   # this one fails, and a failure is a result
burhan lens stuck --at S6 --passage 12:87 --source "the translation and tafsir you read" --action "report the failure and name what to try next"

# 5. Write the claim. Failed tests come first, and each statement names the tests it rests on.
cat > claim.md <<'EOF'
# Median or mean when readings have spikes
Status: draft
## What failed
## Claim
On readings with spikes, the median had {{E3:.0f}}% lower error than the mean. [tests: S1, K1]
## Scope
Made-up readings with rare, large spikes.
## Layers
### Established
none
### Measured
The error was {{E1:.2f}} for the median and {{E2:.2f}} for the mean on spiky sets. [tests: S1, K1]
### Inference
On clean sets the median had {{E6:.0f}}% higher error, so it is not a free replacement.
### Conjecture
A mean that drops the extreme readings may do well on both.
### Open
A1: whether real spikes are as rare as these.
## Given, not learned
none
## Deviations and reruns
none
EOF
burhan failures                     # writes the failed tests under "What failed"
burhan check                        # every rule a machine can check
burhan promote claimed              # writes the status, once it is earned
burhan render                       # claim.rendered.md, with a source for every number
burhan verify pack                  # verification_request.md, for somebody who did not do the work
```

`burhan status` always says what comes next. To run without the lens, start with
`burhan init --lens none` and leave out the `burhan lens` lines. On Windows, use Git Bash and write
`python` where your system has no `python3`.

Now give the folder and `verification_request.md` to a separate person or agent. They write what they
found in `report.md`. If they confirm the claim, record it, search once more, and pass the last gate:

```bash
burhan verify record --by "the verifier's name" --result confirmed --independent --report report.md
echo "| 4 | $(date +%F) | the web | median or mean with outliers | example row | nothing found |" >> novelty.md
burhan lens G3 --passage 2:111 --source "the translation and tafsir you read" --action "search once more before claiming"
burhan gate g3
burhan promote machine_checked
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
run `burhan check` in the run folder, with `--without-data` when the held-out data is not in the checkout.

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
a test. With the lens on, each gate asks for its lens line first. What the gates and tests measure is the same
either way. A run can turn it off with `--lens none`. See [docs/lens.md](docs/lens.md).

## Honest limits

- The hooks are guard rails, not a sandbox. A determined agent can get around them. The
  independent verifier is the real defence.
- The checks catch untraced numbers, missing verdicts, unreported failures and unlogged
  sources. They cannot tell whether an inference is sound. That is the verifier's job, and
  the reader's.
- A novelty gate cannot prove novelty. It can only show how hard you looked.
- Verification by another AI agent is not peer review. The status ladder keeps them apart.
- The typed-number check finds digits, not number words such as "three times". Some digits written against a word
  are missed too: [docs/cli.md](docs/cli.md#numbers-typed-in-the-claim) lists them.
- The check that a source was opened compares the claim with a log that the author writes.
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
