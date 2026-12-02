# Failure classes

![Nineteen failure classes and the first diagnostic check for each.](../assets/diagrams/17-failure-classes.webp)

When a test fails, name exactly one class before changing anything. Each class has a first
check and a matching fix. If the same class comes up twice, stop adjusting and recurse on the
stuck part.

| # | Class | First check | Matching fix |
| --- | --- | --- | --- |
| 1 | Wrong or artefactual data | Inspect raw data; change the instrument or source | Re-measure with different systematics |
| 2 | Flexible analysis, leakage or proxy | Rerun on untouched data with the plan fixed | Strict splits; measure the real target |
| 3 | Insensitive test or noise floor | Compute what effect the test could detect | Raise sensitivity, or report only a bound |
| 4 | Wrong interpretation | List rival readings and what each predicts | Find the observation that separates them |
| 5 | Wrong load-bearing assumption | Does every method fail at the same point? | Back to S2; swap the premise |
| 6 | Representation wall | Can the problem even be stated cleanly? | Restate it in another formalism |
| 7 | True barrier | Is there a theorem or limit ruling out this family? | Change the family, or return BLOCKED |
| 8 | Proof gap or own error | Isolate the exact failing step | Repair locally, or revisit a dropped branch |
| 9 | Implementation or scaling | Does it work small and fail large? | Profile; change tool or language |
| 10 | Rejected or premature | Is the evidence strong and the mechanism missing? | Supply the mechanism; park with notes |
| 11 | Built on a false claim by others | Was the base result independently reproduced? | Rebuild on replicated ground only |
| 12 | Rushed or disputed claim | Has it passed independent checks? | Staged status labels; timestamps |
| 13 | Fabricated or untraceable output | Can every citation, number and step be traced to a source or a rerun? | Delete what cannot be traced; rerun |
| 14 | Scope drift | Compare the final statement with the problem card, word by word | Restate, or label the result as the weaker one |
| 15 | Self-grading | Did the generator judge its own work? | Verifier with a separate context |
| 16 | Consensus pull or agreeing with the user | Does the answer mirror the textbook or the user's hope? | Hide the hope; rerun S4; ask for the strongest opposing case |
| 17 | Premature refusal | Was "impossible" said with no barrier named? | Never-refuse protocol |
| 18 | Lost state | Were earlier decisions forgotten or contradicted? | Reload the state files; shorten the task |
| 19 | Information limit | Does the test need knowledge the training data does not hold? | Ask what knowledge to add, not which model to build |

Classes 13 to 18 are the ones AI agents add to the classical list. Class 19 was added after a
run where no architecture could fix an extrapolation the data did not determine.
