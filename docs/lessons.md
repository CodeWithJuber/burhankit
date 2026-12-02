# Lessons: how the rules were earned

![The lessons that led to the gates, tighter evaluation, and separate verification from URA v1 to v2.3.](../assets/diagrams/18-method-evolution.webp)

The method is revised after every run, and each revision names the mistake that caused it.
The runs behind these lessons were a series of small machine-learning experiments on learned
physics simulators. Their details are not needed to use the rules.

## Version 1

A state machine drawn from patterns in well-known research histories and from the author's
own method: simplify the problem until a layman can repeat it, generalise, climb from plain
idea to maths to data to proof to algorithm, treat a stuck step as its own research, learn
from past failures and similar cases, criticise the old answer, adjust by small signed steps,
look at how nature solves it.

## Version 2: two gates

| Mistake | Rule |
| --- | --- |
| A whole pilot rebuilt results that were already published | G1: the novelty gate, before any code |
| Effort went into a question that could not matter much | G2: the worth gate, scored by a critic |
| The success test compared against a weak baseline | The success test names the strongest baseline |
| An average error hid where the model failed | Split every error by event or regime |
| A perfect score turned out to be a test artefact | A perfect result is checked for an artefact first |
| Built-in structure was reported as if learned | "Given, not learned" on every claim |
| The builder verified its own work | Without a separate verifier, status stays at `claimed` |

## Version 2.1

| Mistake | Rule |
| --- | --- |
| A kill test fired on a working mechanism because it measured a mixture of two effects | A kill test is measured where the mechanism acts; the card also names a must-not-move number |
| One method changed two things, so its gain could not be attributed | Plan the ablation or factorial on the card |
| An analysis designed after the test set was opened was treated as evidence | Confirm it on fresh data, prediction written first |
| A diagnosis from the previous run was inherited as fact, and was half wrong | Each inference from the last run becomes a measurement at the start of the next |
| The model was blamed for error that belonged to the simulator | Measure the ground truth against a finer version of itself |

## Version 2.2

| Mistake | Rule |
| --- | --- |
| Part of a gain came from somewhere the hypothesis did not mention | Keep a must-not-move number; it is what caught this |
| A bound was "confirmed" at the 95th percentile and false at the maximum | A guarantee is tested on the worst case |
| A reference value was reused after the test world changed | Every reference first scores near zero on its own world |
| The novelty search missed the closest paper | Chase the nearest paper's citations and newest competitors |
| More architecture was thrown at a gap the data could not close | The information check: failure class 19 |

## Version 2.3: the first independent verification

A separate agent rechecked two finished runs. Every number held. The story around the
numbers did not fully hold.

| Mistake | Rule |
| --- | --- |
| The headline gain was already present at training conditions, so it was not evidence of the claimed effect | Measure against the control that differs only in the claimed factor, as the gain beyond baseline conditions |
| A test set named for a condition lost that condition partway through | The named condition holds for the whole test, or parts are reported separately |
| The claim list sent to the verifier left out the failed pre-registered tests | The verifier gets every verdict, failed ones first |
| Four runs were checked only by their builder | A separate verifier at the end of every run that ends in a claim |

## Version 2.3 in this kit

The kit turns the rules a machine can check into commands, hooks and checks, and adds:
numbers enter a claim only through a ledger, and an assumptions log that caps a claim at
conjecture while anything it rests on is unresolved.
