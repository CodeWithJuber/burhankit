# Claim

Status: claimed

This is a method pilot. It reproduces a textbook result to show how the kit is used. Nothing here is presented
as new research. It repeats an earlier run of the same method on new held-out data, so its tests are a replication
and not blind predictions.

## What failed
M1: FAIL. on held-out Gaussian trials, median-of-means error is no more than 10% above the mean's. {pass if E7 <= 10}

## Claim
On heavy-tailed trials of 50 (constant) samples, median-of-means with 10 blocks had 67.3% lower mean absolute error
than the plain mean (0.255 against 0.778), and was better on 4 of the 4 held-out folds.
[tests: S1, K1]

## Scope
One heavy-tailed distribution (symmetric, tail index 1.5 (constant)), one sample size, one block count, 200
held-out trials per distribution, simulated data with a known centre.

## Layers

### Established
That median-of-means is a known robust estimator is general knowledge here. No source was opened during this run,
so none is cited.

### Measured
On Gaussian trials median-of-means cost more: its error was 0.1369 against 0.1167 for the
plain mean, 17.4% higher. M1 and P1 judge this same number, so they are one finding and not two. [tests: P1]

### Inference
That cost is above the limit of 10% (constant) on the card, and median-of-means was better on 0 of the 4 Gaussian
folds. As a default estimator for data that may be well behaved, it does not meet the requirement.

The plain mean did better on Gaussian data. On heavy tails it is a weak rival, so the gain is a gain over a weak
rival. It comes from limiting the damage one extreme value can do to a single block. The cost on Gaussian data is
the price of taking a median of block averages in place of one average.

### Conjecture
More than 10 blocks would raise the gain on heavy tails and the cost on Gaussian data together. Development
data pointed that way. It was not tested on held-out data.

### Open
A2: whether these sizes carry over to other tail indices and sample sizes. A3: whether they carry over to other
shapes, above all to skewed ones. A sweep over them, with its own card, would settle both.

How stable the size of the gain is. This run gives no interval for it, and with heavy tails a few extreme trials can
carry it. The verifier worked out intervals; they are in `verification_report.md`.

How the number of blocks was chosen. `explore.py` compares several on development data, but its output was not saved.

## Given, not learned
The block count was picked by hand on development data. The true centre is known in simulation.

## Deviations and reruns
none

## What a stronger claim would need
Intervals in the frozen evaluation, several tail indices, shapes and sample sizes, and a comparison with other robust
estimators. In the verifier's own check a trimmed mean did better than median-of-means on both kinds of data.

## Provenance

Every number above was read from these sources by `burhan render`.

| Id | Value | Source | What it is |
| --- | --- | --- | --- |
| C2 | 50 | constant | constant |
| E9 | 10 | results.json#k_blocks (sha256 ae61e6108337) | evaluation 1 |
| E3 | 67.25 | computed: 100 * (1 - E2 / E1) | computed from evaluation results |
| E2 | 0.2547 | results.json#heavy.mom_error (sha256 ae61e6108337) | evaluation 1 |
| E1 | 0.7779 | results.json#heavy.mean_error (sha256 ae61e6108337) | evaluation 1 |
| E4 | 4 | results.json#heavy.folds_where_mom_is_better (sha256 ae61e6108337) | evaluation 1 |
| E11 | 4 | results.json#folds (sha256 ae61e6108337) | evaluation 1 |
| C3 | 1.5 | constant | constant |
| E10 | 200 | results.json#trials_per_distribution (sha256 ae61e6108337) | evaluation 1 |
| E6 | 0.1369 | results.json#gauss.mom_error (sha256 ae61e6108337) | evaluation 1 |
| E5 | 0.1167 | results.json#gauss.mean_error (sha256 ae61e6108337) | evaluation 1 |
| E7 | 17.35 | computed: 100 * (E6 / E5 - 1) | computed from evaluation results |
| C1 | 10 | constant | constant |
| E8 | 0 | results.json#gauss.folds_where_mom_is_better (sha256 ae61e6108337) | evaluation 1 |
