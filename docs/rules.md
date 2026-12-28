# The rules

![The research rules cover numerical provenance, pre-registration, fair comparison, separate review, and bounded claims.](../assets/diagrams/16-research-rules.webp)

Twenty-three rules. Each exists because a specific failure happened, to us or to someone else.
The picture shows the first seventeen. The rules file in every run and the research skill use the same numbers.
The right-hand column says what in the kit enforces it. Rules the machine cannot check are
marked "agent", and rest on the agent prompts and on the verifier.

| # | Rule | Why | Enforced by |
| --- | --- | --- | --- |
| 1 | No number without a source | A model can produce a plausible number from nothing | `burhan check` rejects every typed number in `claim.md`, with counts, units and ranges; numbers come from `evidence.json` as `{{E1}}`. An entry keeps the hash of its file, and `burhan render` writes "constant", "exploratory", "from typed numbers" or "uses the typed number 9.0" beside a number the evaluation did not simply measure. `burhan check` warns when one stands under Claim or Measured. A file from another tool is stored as reported material (`burhan import`) and feeds no number |
| 2 | No arithmetic in your head | Percentages worked out in prose are often wrong | Ledger expressions (`--expr`) are computed by the tool |
| 3 | Write the test before the result, and make sure it can fail | A test written after the result always passes. A test that measures something which cannot move passes or fails for no reason | `burhan freeze` hashes the card, the scripts and the one evaluation command; `burhan check` fails if they change. A test may carry its threshold as a rule, `{pass if E3 >= 10}`, and then the tool gives the verdict. A test linked to a hypothesis after the evaluation cannot support it. On the rehearsal the agent checks each test's number for the control alone |
| 4 | Held-out data opens once | Every extra look tunes the method to the test set | `burhan seal` moves the file into `.burhan/vault` and `burhan eval` puts it back; the pre-tool hook blocks reading or listing the vault; a rerun, or data sealed after the freeze, needs a reason and becomes a deviation |
| 5 | Do not assume: look it up, measure it, or label it | Unstated assumptions become stated facts by the end of a report. A measurement of the easy case gets quoted for every case | `burhan assume`; `resolve --how measured` needs `--covers`, the cases the measurement covered; an open assumption must sit under Conjecture or Open or the check fails |
| 6 | Label every statement | Readers cannot tell measured from guessed | `claim.md` must have all five layers. Text above the first section, directly under Layers or in a section the template does not have is refused, because no check reads it |
| 7 | Failures first; a fired kill test stands | The temptation is to argue a failed test away | `burhan failures` writes each failed test under "What failed", and `burhan check` wants every one of them there. Every statement under Claim and Measured names its tests, `[tests: S1]`, and may not rest on a failed or missing one. Changing a verdict is a logged deviation |
| 8 | Compare against the control that differs only in the claimed factor, write down exactly what each arm is given, and let the interval include seed variance: a t interval over seeds, never one run per side | A large gain over a weak baseline says nothing about the mechanism; "the same information" is easy to say and often untrue; and a gain between trained models moves with the training seed | agent, verifier; `burhan stats` refuses an interval from one run per side |
| 9 | After-the-fact analysis is exploration, and so is your explanation of a result | Patterns found by looking are not predictions. The first story for why a test failed is a new claim with no test of its own | agent; reruns and amendments are logged and must be reported; an explanation sits under Inference until it has its own test |
| 10 | Check the instrument before designing the method, and before blaming the model | References and baselines break when the setting changes, and a method built for an assumed world fails in the real one | agent, card template |
| 11 | A named condition holds for the whole test, a test covers one kind of event, and a must-not-move test covers every world the run tests | A "fast" test that slows down is mostly a slow test; one mean over two kinds of event hides both; a cost can hide in the world the must-not-move test left out | agent, verifier |
| 12 | You do not grade your own work | The builder shares the builder's blind spots | Status above `claimed` needs `burhan verify record --independent`; the three human levels need `burhan review approve`, which works only at a terminal |
| 13 | Cite only what you opened | Invented references look exactly like real ones | Every URL, arXiv number and DOI in `claim.md` must be logged with `burhan source add` or appear in `novelty.md` |
| 14 | Never refuse, never fake | Refusing and faking are the two cheap ways out | agent |
| 15 | Log every deviation | Quiet changes to the plan are how pre-registration dies | Frozen files are locked by the hook; `burhan amend` logs a `D` id the claim must report. An evaluation is on record before it starts, so a crashed or killed one stays there. Each line of the log carries the hash of the line before it |
| 16 | Bound the claim; list what was given | A claim grows in the retelling, and a gain measured in a setting you built can belong to the setting | `claim.md` needs Scope and "Given, not learned"; the agent names the properties of the setting the effect depends on |
| 17 | Rehearse the evaluation before the freeze | A crash found after the freeze costs an amendment or a second look at the test data | `burhan dry` runs the command on the card, with other data arguments only, while sealed files are out of reach; `burhan freeze` needs a clean rehearsal of the script as it stands |
| 18 | Count a search once, and say when the search was thin | Ten rows with the same query look like ten searches | `burhan gate g1` counts different queries that have a date and a place. `--verdict new` needs a reason when a row says "known"; a provisional G1 must appear as "provisional" in the claim |
| 19 | After five returns to the problem, a person decides | A run can go round G1 and G2 without end, and each round looks like progress | `burhan gate` and `burhan check` stop the run until a person's decision to go on is recorded |
| 20 | A person's approval comes from a person | An agent that can record the approval can also give it | The pre-tool hook refuses `burhan review approve` and `reject` from an agent. The command itself needs a terminal, a name and a code shown on the screen |
| 21 | When a result changes, everything that rests on it is open again | A new result can leave the old verdict and the old verification standing beside it | Each verdict and verification keeps the hashes of what it rests on. After a change `burhan check` fails until it is done again. A verdict needs a number from an evaluation that finished cleanly |
| 22 | A status is earned, not typed | The word "accepted" costs nothing to write | `burhan promote` checks the proof of a level and writes it; `burhan check` refuses a level that was only typed |
| 23 | A stuck part gets a run of its own, inside limits, and the parent still runs its own test | Research on one stuck part can go on without end, and its answer can slip into the parent as if it had been measured there | `burhan child start` counts depth, questions and hours for the whole tree. The answer comes back as reported material, passes no test, and keeps the claim a draft until the child has ended |

## Three questions to ask before any sentence in a report

1. Did I measure this, read it in a source I opened, or reason to it? If none, it is a
   conjecture, and the sentence must say so.
2. Could this number be traced by someone else to a file and a command?
3. If the opposite had come out, would I have reported it the same way?

## What the hooks are, and are not

The hooks stop the common accidents: opening test data early, editing a frozen script,
finishing a turn with a claim that fails its checks. They are guard rails. They are not a
sandbox, and a determined agent can route around them. The vault is not a lock either: it stops
accidents and shortcuts, and anyone with a shell can still unpack it. The independent verifier is the real
defence, which is why the status ladder needs one.

What the hook for shell commands is known to miss: a file name put together while the command runs (`data/$f.csv`),
a script that names the file and is run by a later command, and a clean-up started from inside a program. It also
refuses some harmless commands, such as `test -f` on a sealed file. The message says what to do instead.
