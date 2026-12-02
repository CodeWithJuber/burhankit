# Burhan

[![CI](https://github.com/CodeWithJuber/burhankit/actions/workflows/ci.yml/badge.svg)](https://github.com/CodeWithJuber/burhankit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![Version 0.1.0](https://img.shields.io/badge/version-0.1.0-teal.svg)](pyproject.toml)

**A research kit for AI agents that will not claim what it has not proved.**

Burhan (بُرْهَان) means proof. The name comes from a challenge in the Quran,
[2:111](https://quran.com/2:111): "Produce your evidence, if you are telling the truth"
(Abdel Haleem's translation). That one line is the whole design.

AI agents are fast at research and unreliable at reporting it. They state numbers nobody
measured, turn assumptions into facts, grade their own work and call it verified. Burhan is a
method plus the tooling that enforces it, for any kind of research: experiments, data
analysis, engineering benchmarks, mathematics, literature reviews.

## What it enforces

| The failure | What Burhan does about it |
| --- | --- |
| A number that was never measured | Numbers reach a claim only through a ledger that reads them from result files. Typed numbers fail the check |
| A test written after the result | The problem card and the evaluation are frozen and hashed first |
| Peeking at test data | Held-out data is sealed. A hook blocks the agent from opening it before the frozen evaluation, which runs once |
| An assumption that became a fact | Assumptions are logged. An unresolved one caps the claim at conjecture |
| A failed test argued away | Failed tests are reported first, by id. A fired kill test stands |
| Self-graded work | Status cannot rise above `claimed` without an independent verifier, who gets the failures first |
| An invented reference | Every cited link must be logged as opened |
| "It is new" with no search | A novelty gate needs logged searches, and repeats before the claim |

Sixteen rules in all: [docs/rules.md](docs/rules.md). The method behind them:
[docs/algorithm.md](docs/algorithm.md). How each rule was earned from a real mistake:
[docs/lessons.md](docs/lessons.md).

## What is in the kit

- **`burhan` CLI**: one small Python tool, standard library only (Python 3.11 or newer). Works with any agent or none.
- **Claude Code plugin**: skills (`/burhan:start`, `gate`, `test`, `claim`, `verify`, `status`),
  five agents (verifier, critic, librarian, generator, lens reader) and three hooks.
- **`AGENTS.md` rules file**: dropped into every run, read by any agent that supports it.
- **Templates**: problem card, novelty log, claim, lens log.
- **Small-sample statistics**: bootstrap interval, permutation test, Holm correction.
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
burhan seal data/heldout.json
burhan freeze

# 4. Open the held-out data once, through the frozen evaluation.
burhan eval -- python evaluate.py
burhan evidence add E1 --source results.json#model.error
burhan evidence add E2 --source results.json#baseline.error
burhan evidence add E3 --expr "100 * (1 - E1 / E2)"
burhan verdict S1 pass --evidence E3
burhan verdict M1 fail --evidence E4               # a failure is a result

# 5. Write claim.md with {{E3:.1f}} placeholders, failures first.
burhan check                                        # every machine-checkable rule
burhan render                                       # claim.rendered.md with provenance

# 6. Independent verification, then the last gate.
burhan verify pack
burhan verify record --by verifier --result partly --independent --report report.md
burhan gate g3
```

## Use it with an AI agent

**Claude Code.** Install the plugin:

```
/plugin marketplace add CodeWithJuber/burhankit
/plugin install burhan@burhankit
```

Then `/burhan:start` in a project folder. The hooks then do three things without being asked:
tell the agent the state of the run at session start, block it from reading sealed data or
editing frozen files, and stop it from ending a turn on a claim that fails its checks.

**Any other agent** (Codex, Cursor, Gemini CLI and others). `burhan init` writes `AGENTS.md`
into the run folder with the rules and the loop. Install the CLI so the agent can call it.

**No agent.** The CLI and the templates work for a person just as well.

**Git and CI.** `hooks/git/pre-commit` blocks a commit whose claim fails `burhan check`. In CI,
run `burhan check` in the run folder.

More: [docs/integrations.md](docs/integrations.md), [docs/cli.md](docs/cli.md).

## Worked example

[examples/median-of-means](examples/median-of-means) asks whether a robust estimator beats the
plain mean. Its success test passed, its kill test did not fire, and its must-not-move test
failed, so the claim opens with the failure. Every number in the claim is read from
`results.json` by the ledger. `burhan check` passes on it in CI.

## The lens

The method opens every step with a question about conduct: why this problem, who already
knows, where is the proof, am I claiming more than I know. A lens ties those questions to a
text the researcher holds to. The author's lens is the Quran (`burhan init --lens quranic`),
used under strict rules: text fetched from a canonical source and never quoted from memory,
reflection labelled as reflection, no "scientific miracle" claims, and the lens never decides
a test. It is optional, and the checks are identical without it. See [docs/lens.md](docs/lens.md).

## Honest limits

- The hooks are guard rails, not a sandbox. A determined agent can get around them. The
  independent verifier is the real defence.
- The checks catch untraced numbers, missing verdicts, unreported failures and unlogged
  sources. They cannot tell whether an inference is sound. That is the verifier's job, and
  the reader's.
- A novelty gate cannot prove novelty. It can only show how hard you looked.
- Verification by another AI agent is not peer review. The status ladder keeps them apart.
- The typed-number check looks for decimals and percentages. `--strict-numbers` flags every
  number.
- Version 0.1. The CLI is covered by tests, the plugin passes `claude plugin validate`, and the
  hooks were tested against the documented hook input. It has had little use in the wild yet.

## Contributing

A new rule needs three things: the mistake that earned it, the check that enforces it, and a
test. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. See [LICENSE](LICENSE).
