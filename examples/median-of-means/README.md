# Worked example: median-of-means against the mean

![The worked pilot leads with a failed Gaussian guard test, then reports lower heavy-tailed error and its limits.](../../assets/diagrams/10-median-of-means-pilot.webp)

A complete run, small enough to read in ten minutes. It is a method pilot: the result is
textbook material, and the point is to show the kit at work.

| File | What it is |
| --- | --- |
| `card.md` | The problem card, frozen before the held-out data was opened. Its tests carry rules, so the tool gave the verdicts |
| `make_data.py`, `data/` | Development trials (seed 1) and held-out trials (seed 3), sealed until the evaluation |
| `explore.py` | Development only: picks the number of blocks. Never reads the held-out file |
| `estimators.py`, `evaluate.py` | The frozen files |
| `results.json` | Written by the one evaluation run |
| `evidence.json` | The ledger: each number in the claim and where it comes from |
| `claim.md`, `claim.rendered.md` | The claim with placeholders, and with the numbers filled in |
| `verification_request.md`, `verification_report.md` | What the separate verifier was given, and what it found |
| `.burhan/` | Run state, the log of every action, and the manifest of the evaluation |

What happened: the success test passed, the kill test did not fire, and the must-not-move test
failed. The guard was set by a requirement (a cost of at most 10% on well-behaved data), and
development data already hinted it would fail. It was kept as written, and the claim opens
with it.

This is the second run. Version 0.1 of the kit came with a run on other held-out data (seed 2), and the
card says what that one found. That data had been opened, so this run drew new data.

The verifier was a separate AI agent with its own context. It rebuilt every number, and it read the claim
three times, because the text was corrected after each of the first two reports. Read its report for the
problems that remain. The largest one is about the size of the gain: in its own extra check, with the same tail
index, a different heavy-tailed shape gave a gain of 57%, and a one-sided one gave 1%. So the 67.3% belongs to
the one distribution tested here.

The status stays `claimed`. A method pilot cannot rise above that, however well it was checked, and a check by
an AI agent is not peer review.

The run was started with `--lens none`, without the Quranic lens. The gates and tests are the same with it.

Try it:

```bash
python3 ../../scripts/burhan status
python3 ../../scripts/burhan evidence show
python3 ../../scripts/burhan check
```

Then break it, and run the check again: type a number into `claim.md`, change a digit in `results.json`,
or delete the line about M1.
