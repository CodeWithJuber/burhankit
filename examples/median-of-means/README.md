# Worked example: median-of-means against the mean

![The worked pilot leads with a failed Gaussian guard test, then reports lower heavy-tailed error and its limits.](../../assets/diagrams/10-median-of-means-pilot.webp)

A complete run, small enough to read in ten minutes. It is a method pilot: the result is
textbook material, and the point is to show the kit at work.

| File | What it is |
| --- | --- |
| `card.md` | The problem card, frozen before the held-out data was opened |
| `make_data.py`, `data/` | Development trials (seed 1) and sealed held-out trials (seed 2) |
| `explore.py` | Development only: picks the number of blocks. Never reads the held-out file |
| `estimators.py`, `evaluate.py` | The frozen files |
| `results.json` | Written by the one evaluation run |
| `evidence.json` | The ledger: each claimed number and where it comes from |
| `claim.md`, `claim.rendered.md` | The claim with placeholders, and with the numbers filled in |
| `.burhan/` | Run state and the log of every action |

What happened: the success test passed, the kill test did not fire, and the must-not-move test
failed. The guard was set by a requirement (a cost of at most 10% on well-behaved data), and
development data already hinted it would fail. It was kept as written, and the claim opens
with it.

Try it:

```bash
python3 ../../scripts/burhan status
python3 ../../scripts/burhan evidence show
python3 ../../scripts/burhan check
```

Then break it: type a number into `claim.md`, or delete the line about M1, and run the check
again.
