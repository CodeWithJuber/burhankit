# Verification request

You are an independent verifier. You did not build this work. Try hard to show it is wrong.

## Rules

1. Work on a copy. Never modify the original folder.
2. Recompute the key numbers with code you write yourself.
3. Where it is cheap, rerun from scratch with a new seed, and test on data nobody has used.
4. Audit for leakage: does anything read held-out data, future states or the answer?
5. Check the comparison is fair: equal training, and a control that differs only in the claimed factor.
6. For each claim report CONFIRMED, PARTLY or NOT CONFIRMED, with your numbers beside the claimed ones.
7. Say whether the interpretation follows from the numbers. Fix nothing.
8. Write the report as one file. It is saved in the run folder and its hash is recorded. If the claim, its numbers or the evaluation change after this request, your verification no longer counts for it.

## Pre-registered tests and their verdicts (failed first)

- M1: FAIL. on held-out Gaussian trials, median-of-means error is no more than 10% above the mean's. {pass if E7 <= 10} Judged on: E7
- K1: PASS. we are wrong if median-of-means is not better than the mean on all 4 held-out folds of heavy-tailed trials. {pass if E4 >= 4} Judged on: E4
- P1: PASS. the cost on Gaussian trials is between 10% and 25%. {pass if E7 >= 10 and E7 <= 25} Judged on: E7
- S1: PASS. on held-out heavy-tailed trials, median-of-means error is at least 50% below the mean's. {pass if E3 >= 50} Judged on: E3

## Deviations logged

- none

## Changes to the card and the frozen files since the freeze

- none

## Open assumptions

- A2: The result carries over to tail indices other than 1.5 and sample sizes other than 50
- A3: the size of the gain also holds for other shapes with the same tail index, above all skewed ones

## Assumptions marked as measured, and what the measurement covered

- none

## Timeline

- card frozen: 2026-12-28T01:15:26Z
- data/heldout.json existed for 8 s before it was sealed
- 12 files existed at the freeze; they are listed with their times in .burhan/manifest_freeze.json. Check which models and results were made before the tests were fixed.

## Claimed numbers

| Id | Value | Source |
| --- | --- | --- |
| E1 | 0.7779 | results.json#heavy.mean_error |
| E2 | 0.2547 | results.json#heavy.mom_error |
| E3 | 67.25 | 100 * (1 - E2 / E1) |
| E4 | 4 | results.json#heavy.folds_where_mom_is_better |
| E5 | 0.1167 | results.json#gauss.mean_error |
| E6 | 0.1369 | results.json#gauss.mom_error |
| E7 | 17.35 | 100 * (E6 / E5 - 1) |
| E8 | 0 | results.json#gauss.folds_where_mom_is_better |
| C1 | 10 | constant |
| E9 | 10 | results.json#k_blocks |
| E10 | 200 | results.json#trials_per_distribution |
| E11 | 4 | results.json#folds |
| C2 | 50 | constant |
| C3 | 1.5 | constant |

## Frozen files (sha256)

- card.md  c6a905368761a46f
- estimators.py  651a8f363f09ec24
- evaluate.py  79b7331b017e26d7

## Evaluation runs

- #1: `python3 evaluate.py data/heldout.json` exit 0. Wrote: results.json. Manifest: .burhan/eval_1.json

The claim itself is in claim.md. Read it after you have formed your own view of the numbers.
