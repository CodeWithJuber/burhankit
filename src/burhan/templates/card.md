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
<!-- One line each, with its own id. S = success, K = kill, M = must-not-move, P = prediction.
A test may end with a rule on ledger ids, like {pass if E3 >= 10} or {pass if E3 >= 10 and E4 < 5}.
The rule is frozen with the card and the tool gives the verdict. Say in the test what E3 will be.
The rule always says when the test PASSES. A kill test passes when it does not fire: for "we are
wrong if B is worse than A", with E3 the gain of B over A, write {pass if E3 > 0}. -->
- S1: TODO success test, against the strongest baseline, with the threshold
- K1: TODO kill test: we are wrong if ..., measured where the mechanism acts
- M1: TODO a number the change should leave alone
- P1: TODO a prediction that could fail

## Data and seeds
TODO what is used to build, what is held out, which seeds. Seal held-out files with `burhan seal`.

## Frozen files
<!-- The evaluation script or analysis plan, inside this folder. These may not change after freeze. -->
- TODO path/to/evaluation_script

## Evaluation command
<!-- One command on one line. It must run a frozen file. `burhan eval` runs exactly this, once, on the
sealed data. Rehearse the same command on development data. Write "none" in a math or review run that
has nothing to execute. -->
TODO python3 path/to/evaluation_script

## Given, not learned
TODO every hint, prior or built-in structure the method is handed

## Budget
TODO time and compute, worked out from one timed unit of the real work; how deep a stuck part may recurse
