# The rules

![The research rules cover numerical provenance, pre-registration, fair comparison, separate review, and bounded claims.](../assets/diagrams/16-research-rules.webp)

Seventeen rules. Each exists because a specific failure happened, to us or to someone else.
The right-hand column says what in the kit enforces it. Rules the machine cannot check are
marked "agent", and rest on the agent prompts and on the verifier.

| # | Rule | Why | Enforced by |
| --- | --- | --- | --- |
| 1 | No number without a source | A model can produce a plausible number from nothing | `burhan check` rejects typed decimals and percentages in `claim.md`; numbers come from `evidence.json` as `{{E1}}` |
| 2 | No arithmetic in your head | Percentages worked out in prose are often wrong | Ledger expressions (`--expr`) are computed by the tool |
| 3 | Write the test before the result, and make sure it can fail | A test written after the result always passes. A test that measures something which cannot move passes or fails for no reason | `burhan freeze` hashes the card and the evaluation; `burhan check` fails if they change. On the rehearsal the agent checks each test's number for the control alone |
| 4 | Held-out data opens once | Every extra look tunes the method to the test set | `burhan seal`; the pre-tool hook blocks reads before the frozen evaluation; a rerun needs a reason and becomes a deviation |
| 5 | Do not assume: look it up, measure it, or label it | Unstated assumptions become stated facts by the end of a report. A measurement of the easy case gets quoted for every case | `burhan assume`; `resolve --how measured` needs `--covers`, the cases the measurement covered; an open assumption must sit under Conjecture or Open or the check fails |
| 6 | Label every statement | Readers cannot tell measured from guessed | `claim.md` must have all five layers |
| 7 | Failures first; a fired kill test stands | The temptation is to argue a failed test away | Every failed test id must appear under "What failed"; changing a verdict is a logged deviation |
| 8 | Compare against the control that differs only in the claimed factor, write down exactly what each arm is given, and let the interval include seed variance | A large gain over a weak baseline says nothing about the mechanism; "the same information" is easy to say and often untrue; and a gain between trained models moves with the training seed | agent, verifier |
| 9 | After-the-fact analysis is exploration, and so is your explanation of a result | Patterns found by looking are not predictions. The first story for why a test failed is a new claim with no test of its own | agent; reruns and amendments are logged and must be reported; an explanation sits under Inference until it has its own test |
| 10 | Check the instrument before designing the method, and before blaming the model | References and baselines break when the setting changes, and a method built for an assumed world fails in the real one | agent, card template |
| 11 | A named condition holds for the whole test, a test covers one kind of event, and a must-not-move test covers every world the run tests | A "fast" test that slows down is mostly a slow test; one mean over two kinds of event hides both; a cost can hide in the world the must-not-move test left out | agent, verifier |
| 12 | You do not grade your own work | The builder shares the builder's blind spots | Status above `claimed` needs `burhan verify record --independent` |
| 13 | Cite only what you opened | Invented references look exactly like real ones | Every URL in `claim.md` must be logged with `burhan source add` or appear in `novelty.md` |
| 14 | Never refuse, never fake | Refusing and faking are the two cheap ways out | agent |
| 15 | Log every deviation | Quiet changes to the plan are how pre-registration dies | Frozen files are locked by the hook; `burhan amend` logs a `D` id the claim must report |
| 16 | Bound the claim; list what was given | A claim grows in the retelling, and a gain measured in a setting you built can belong to the setting | `claim.md` needs Scope and "Given, not learned"; the agent names the properties of the setting the effect depends on |
| 17 | Rehearse the evaluation before the freeze | A crash found after the freeze costs an amendment or a second look at the test data | `burhan dry` runs it with sealed files out of reach; `burhan freeze` needs a clean rehearsal of the script as it stands |

## Three questions to ask before any sentence in a report

1. Did I measure this, read it in a source I opened, or reason to it? If none, it is a
   conjecture, and the sentence must say so.
2. Could this number be traced by someone else to a file and a command?
3. If the opposite had come out, would I have reported it the same way?

## What the hooks are, and are not

The hooks stop the common accidents: opening test data early, editing a frozen script,
finishing a turn with a claim that fails its checks. They are guard rails. They are not a
sandbox, and a determined agent can route around them. The independent verifier is the real
defence, which is why the status ladder needs one.
