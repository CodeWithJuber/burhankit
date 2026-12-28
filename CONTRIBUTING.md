# Contributing

## Ground rules

- Standard library only. The kit must run on Python 3.11 or newer with nothing to install.
- A new rule needs three things: the mistake that earned it (add it to `docs/lessons.md`),
  the check or hook that enforces it, and a test.
- Never weaken a check to make an example pass. Change the example.
- Plain writing. Short sentences, no hype, no em dashes.
- Any research claim made in this repository follows the kit: a run folder that passes
  `burhan check`.

## Develop

```bash
python3 scripts/build.py generate    # after a change to skills, agents, hooks or the version
python3 scripts/build.py check
python3 -m unittest discover -s tests -v
(cd examples/median-of-means && python3 ../../scripts/burhan check)
claude plugin validate .            # if you have Claude Code
```

## Commits and pull requests

Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`). One concern per pull request. Say
what changed, why, and how you tested it.

## Releasing

Only a maintainer releases. The version is the one line in `src/burhan/__init__.py`.

1. Put the date into the changelog heading, `## 0.2.0 - 2027-01-15`, and leave an empty `## Unreleased` above it.
2. Run `python3 scripts/build.py generate` and then `python3 scripts/build.py release-check v0.2.0`. It names anything
   that still disagrees. Commit.
3. Start the Release workflow by hand with the tag. That is a dry run and publishes nothing.
4. Publish a GitHub release with that tag. The workflow attaches the package, the checksums and the provenance.
