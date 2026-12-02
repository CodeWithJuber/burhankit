# Claim

Status: claimed

This is a method pilot. It reproduces a textbook result to show how the kit is used. Nothing
here is presented as new research.

## What failed
M1 failed. On held-out Gaussian trials, median-of-means had 13.0% higher error than the
plain mean, above the `10%` limit written on the card. It was worse on every fold: better
on 0 of 4. As a default estimator for data that may be well behaved, it does not meet the
requirement.

## Claim
On heavy-tailed trials of 50 samples, median-of-means with 10 blocks had 67.8% lower mean
absolute error than the plain mean (0.249 against 0.772), and was better on 4 of 4
held-out folds. On Gaussian trials it cost 13.0% (0.1385 against 0.1226).

## Scope
One heavy-tailed distribution (symmetric, tail index `1.5`), one sample size, one block count,
200 held-out trials per distribution, simulated data with a known centre.

## Layers

### Established
Median-of-means is a standard robust estimator. No source was opened during this run, so none
is cited.

### Measured
S1 passed and K1 did not fire. M1 failed. P1 held: the Gaussian cost fell inside the predicted
band.

### Inference
The gain comes from limiting the damage one extreme value can do to a single block. The cost
on Gaussian data is the price of taking a median of block averages in place of one average.

### Conjecture
A larger block count would raise the gain on heavy tails and the cost on Gaussian data
together. Development data pointed that way; it was not tested on held-out data.

### Open
A2: whether these sizes carry over to other tail indices and sample sizes. A sweep over both,
with its own card, would settle it.

## Given, not learned
The block count was picked by hand on development data. The true centre is known in simulation.

## Deviations and reruns
none

## What a stronger claim would need
Several tail indices and sample sizes, a comparison with other robust estimators such as the
trimmed mean, and a verifier with a separate context.

## Provenance

Every number above was read from these sources by `burhan render`.

| Id | Value | Source |
| --- | --- | --- |
| E7 | 13.01 | computed: 100 * (E6 / E5 - 1) |
| E8 | 0 | results.json#gauss.folds_where_mom_is_better (sha256 e5de7fd3d1a9) |
| E3 | 67.77 | computed: 100 * (1 - E2 / E1) |
| E2 | 0.249 | results.json#heavy.mom_error (sha256 e5de7fd3d1a9) |
| E1 | 0.7724 | results.json#heavy.mean_error (sha256 e5de7fd3d1a9) |
| E4 | 4 | results.json#heavy.folds_where_mom_is_better (sha256 e5de7fd3d1a9) |
| E6 | 0.1385 | results.json#gauss.mom_error (sha256 e5de7fd3d1a9) |
| E5 | 0.1226 | results.json#gauss.mean_error (sha256 e5de7fd3d1a9) |
