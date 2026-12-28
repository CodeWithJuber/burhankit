# Problem card

Type: empirical
Mode: pilot

## Question
When the centre of a distribution is estimated from 50 samples, does median-of-means beat the
plain mean on heavy-tailed data, and what does it cost on well-behaved data?

## In plain words
Averaging is the usual way to find the middle of some numbers. A few wild values can throw an
average far off. Median-of-means splits the numbers into blocks, averages each block, and takes
the middle of those averages. We ask how much that helps when wild values are common, and how
much it hurts when there are none.

## Intention
A small, fully worked run that shows how the kit is used, including a guard test that bites.

## Gap measure
Mean absolute error of the estimate over held-out trials. The true centre is 0.

## Strongest baseline
The plain mean, which is the best possible estimator on Gaussian data. It is also the control:
the two estimators see the same samples and differ only in how they combine them.

## Hypothesis
Median-of-means has much lower error on heavy-tailed data because one wild value can spoil only
one block. Development data suggests it costs about 18% on Gaussian data. The requirement for a
default estimator is a cost of no more than 10%, so M1 is expected to fail. It stays as written,
because a guard is set by the requirement and not tuned until it passes.

This run repeats an earlier one with the same method and new held-out data. The earlier run found
67.8% lower error on heavy-tailed data and a cost of 13.0% on Gaussian data, so these tests are a
replication and not blind predictions.

## Tests
In the ledger, E3 is the percent reduction in error on heavy-tailed trials, E4 the number of the 4
heavy-tailed folds where median-of-means is better, and E7 the percent cost on Gaussian trials.
- S1: on held-out heavy-tailed trials, median-of-means error is at least 50% below the mean's. {pass if E3 >= 50}
- K1: we are wrong if median-of-means is not better than the mean on all 4 held-out folds of heavy-tailed trials. {pass if E4 >= 4}
- M1: on held-out Gaussian trials, median-of-means error is no more than 10% above the mean's. {pass if E7 <= 10}
- P1: the cost on Gaussian trials is between 10% and 25%. {pass if E7 >= 10 and E7 <= 25}

## Data and seeds
`make_data.py` draws 200 trials of 50 samples per distribution. Seed 1 gives the development
file, seed 3 the held-out file. The number of blocks was chosen on development data only
(`explore.py`). `data/heldout.json` is sealed.

## Frozen files
- evaluate.py
- estimators.py

## Evaluation command
python3 evaluate.py data/heldout.json

## Given, not learned
The number of blocks (10) was picked by hand from three options on development data. The
true centre is known to be 0, which is what makes the error measurable.

## Budget
A few minutes of compute. No recursion.
