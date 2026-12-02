# Claim

Status: claimed

This is a method pilot. It reproduces a textbook result to show how the kit is used. Nothing
here is presented as new research.

## What failed
M1 failed. On held-out Gaussian trials, median-of-means had {{E7:.1f}}% higher error than the
plain mean, above the `10%` limit written on the card. It was worse on every fold: better
on {{E8}} of 4. As a default estimator for data that may be well behaved, it does not meet the
requirement.

## Claim
On heavy-tailed trials of 50 samples, median-of-means with 10 blocks had {{E3:.1f}}% lower mean
absolute error than the plain mean ({{E2:.3f}} against {{E1:.3f}}), and was better on {{E4}} of 4
held-out folds. On Gaussian trials it cost {{E7:.1f}}% ({{E6:.4f}} against {{E5:.4f}}).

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
