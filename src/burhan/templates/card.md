# Problem card

Type: @TYPE@
Mode: @MODE@

<!-- Fill every section before `burhan freeze`. Nothing here may be written after a result is seen.
@HINT@ -->

## Question
TODO one question a result could answer

## In plain words
TODO a paragraph a non-specialist could repeat back

## Intention
TODO written by the human: why this problem

## Gap measure
TODO the number or state that says how far we are: loss, error rate, failing cases, open lemmas.
Also what a probe of the instrument showed before you designed anything: the noise floor, and
how the world or the data actually behaves.

## Strongest baseline
TODO the best existing answer, and the control that differs from your method only in the claimed factor

## Hypothesis
TODO what you expect, and the mechanism you think causes it

## Tests
<!-- One line each, with an id. S = success, K = kill, M = must-not-move, P = prediction. -->
- S1: TODO success test, against the strongest baseline, with the threshold
- K1: TODO kill test: we are wrong if ..., measured where the mechanism acts
- M1: TODO a number the change should leave alone
- P1: TODO a prediction that could fail

## Data and seeds
TODO what is used to build, what is held out, which seeds. Seal held-out files with `burhan seal`.

## Frozen files
<!-- The evaluation script or analysis plan. These may not change after freeze. -->
- TODO path/to/evaluation_script

## Given, not learned
TODO every hint, prior or built-in structure the method is handed

## Budget
TODO time and compute, worked out from one timed unit of the real work; how deep a stuck part may recurse
