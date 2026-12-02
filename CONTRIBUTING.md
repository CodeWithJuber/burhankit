# Contributing

## Ground rules

- Standard library only. The kit must run anywhere Python 3.9 runs, with nothing to install.
- A new rule needs three things: the mistake that earned it (add it to `docs/lessons.md`),
  the check or hook that enforces it, and a test.
- Never weaken a check to make an example pass. Change the example.
- Plain writing. Short sentences, no hype, no em dashes.
- Any research claim made in this repository follows the kit: a run folder that passes
  `burhan check`.

## Develop

```bash
python3 -m unittest discover -s tests -v
(cd examples/median-of-means && python3 ../../scripts/burhan check)
claude plugin validate .            # if you have Claude Code
```

## Commits and pull requests

Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`). One concern per pull request. Say
what changed, why, and how you tested it.
