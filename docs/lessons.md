# Lessons: how the rules were earned

![URA v1 to v2.4, from repeatable research and novelty gates to independent verification and development-data rehearsal.](../assets/diagrams/18-method-evolution.webp)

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

The author also set a third rule for version 2: with a lens, every state opens with its own
question and passage. On 20 December 2026 the author added that the lens matters most when the
work is stuck, so a stuck point gets its own lens line too. The same day the author defined the
step: "apni thinking ko shift karna means 360 means opposite soch", then clarified: "We have
360 only means shift your thinking". So the whole of a step's scale is one full turn (360°) of
one's own thinking: 10% turns the thinking 36°, 20% turns it 72°, and -10% turns it 36° back.

| Mistake | Rule |
| --- | --- |
| A whole pilot rebuilt results that were already published | G1: the novelty gate, before any code |
| Effort went into a question that could not matter much | G2: the worth gate, scored by a critic |
| The success test compared against a weak baseline | The success test names the strongest baseline |
| An average error hid where the model failed | Split every error by event or regime |
| A perfect score turned out to be a test artefact | A perfect result is checked for an artefact first |
| Built-in structure was reported as if learned | "Given, not learned" on every claim |
| The builder verified its own work | Without a separate verifier, status stays at `claimed` |
| Two changes were stacked once, and their interaction was not tested | Stacking is allowed only as the +20% step, with the interaction logged as untested |
| A change was tried once at one size and then dropped | A change is dropped only after its reverse and half-size steps are tried, or the reason for stopping is logged |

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
numbers enter a claim only through a ledger, and an assumptions log whose open entries the claim
must list under Conjecture or Open.

## Version 2.4: the first run made with this kit

The kit was used to test two earlier claims in a physics engine their author did not write.
The headline claim did not survive. The kit caught typed numbers in the claim twice.

| Mistake | Rule |
| --- | --- |
| The evaluation script crashed on its first rehearsal, minutes before it would have been frozen | Rehearse the evaluation on development data before the freeze: `burhan dry` |
| The first design assumed an instant event; one probe of the engine showed it lasts several steps | Probe the instrument before designing the method, and write what it showed on the card |
| The work took three times the planned time and controls had to be cut | Time one unit of work before writing the budget; cut scope on the card before the freeze |
| A gain measured only in a world the author built had been worded as a property of the method | A claim names the properties of the test setting its effect depends on; test in a setting you did not build before widening the wording |
| The effect and its cost cancelled in the summary number | Keep both tests: the summary decides the claim, the test where the mechanism acts explains it |
| The kit had no way to test an existing claim under new conditions | `--mode validation` |

Then the separate verifier reported. Every number held and all seven verdicts stood. The
explanation written beside them did not.

| Mistake | Rule |
| --- | --- |
| The probe covered only the easiest case, and the assumption was marked as measured | A measurement resolves an assumption only for the cases it covered: `--covers` |
| A must-not-move test measured a quantity that could not move | On the rehearsal, check that every test can fail |
| One mean number blended two kinds of event with opposite signs | When the test set mixes kinds of event, write a test for each kind |
| A part outside the tested factor carried most of the error at baseline conditions | Before the freeze, find out which part of the model carries the error |
| The control was said to have the same information as the method, and did not | Write down exactly what each arm is given |
| The first explanation of a failed test was wrong, and only the verifier caught it | An explanation of a result is a new claim: Inference until it has its own test |
| The verifier could not check when the test data and the first models were made | `burhan seal` records how long a file existed unsealed; `burhan freeze` lists every file that already existed |

## After Run 6: the first run under version 2.4

The rehearsal rule caught a crash on its first real use, the recorded timeline let the verifier
confirm that every evaluated model was trained after the freeze, and every number reproduced.
Three things still slipped through.

| Mistake | Rule |
| --- | --- |
| The must-not-move test was written for the three-ball world only; the one-ball world hid a 39% cost at training speed | A must-not-move test covers every world or condition the run tests |
| The interval for the gain resampled trajectories only; a sixth seed of the control moved the three-ball gain from 43% to 25% | An interval for a gain between trained models resamples seeds as well as data, and the card says how many seeds |
| Gate G3 passed with no prior-art search, because a validation run skips G1 and the check depended on G1 | G3 needs at least one logged search when G1 never ran (enforced) |
| A second wrong explanation of a cost, caught by the verifier | No new rule: rule 9 and the verifier did their job |

## Version 0.2 of the kit: what an outside review found

Reviewers read the code and tried to get past it. These holes were found by reading and by trying,
not by a run that went wrong.

| Mistake | Rule |
| --- | --- |
| Sealed files stayed readable in their place. One `cat data/*` opened them, and only the hook stood in the way | Sealed data moves into the vault until the evaluation. The hook is the second guard, not the only one |
| A result file could be edited after the evaluation, and a typed value could enter as `--const` or through `burhan stats`. Neither showed in the claim | A ledger entry keeps the hash and the origin of its file, and the claim says beside the number what it is |
| Only typed decimals and percentages were found. `95 out of 100`, `400ms` and a number in a code span passed | Every typed number in the claim is an error; a chosen number goes in with `--const` |
| `x10 faster`, `ACC93.4`, `[95]` and a line that began with "Status quo" hid their numbers, and `Smith et al., 2023` was refused | The number check was written again against a list of 64 sentences, half with numbers to find and half without |
| A key that held `null` became evidence: `E1 = None` | A source holds a number or true/false |
| The baseline was typed into the expression, `100 * (1 - E2 / 9.0)`, and the result passed as measured | The claim names the typed number, and no test passes on it alone unless the card names it |
| "All tests passed" stood under the title, in no section, and an invented arXiv number stood under Scope. The check passed | The claim has fixed sections, and every link, arXiv number and DOI must be in the source log |
| A chosen number under Claim was marked only on the rendered page | The check warns too |
| Ten rows said "known", and the gate passed with "new" | `new` needs a reason when a row says "known" |
| `burhan stats --out notes.md` replaced a file of notes when it ran outside a run | It replaces only files that `burhan stats` wrote |
| The quick start in the README stopped at its first gate | A test runs the quick start word for word |
| A rehearsal only had to name the script, so another command could stand in for the evaluation | The rehearsal is the command on the card. Only its data arguments may differ |
| Ten copies of one query passed the novelty gate, and a provisional pass was not visible in the claim | Different queries are counted, and the claim says "provisional" |
| The loop from the gates back to the problem had no end | After five returns the run stops until a person decides |
| A full run with the lens needed eleven or more lens lines before the check passed, and a line for the verse 200:500, which does not exist, was accepted | The lens asks at the root question, at the gates and at stuck points. A skip is a full sentence, and a verse must exist |
| `human_explained`, `peer_reviewed` and `accepted` passed the check after they were only typed | The hook refuses `burhan review approve` from an agent and asks for the person |
| The stop hook let a claim through when it could not read its status | A status that cannot be read is a problem, not a draft |
| After a rerun, an amendment or an edited result, the old verdicts and the old verification still counted | Each record keeps the hashes of what it rests on and goes stale when one of them changes |
| `echo evaluate.py` counted as the frozen evaluation | The evaluation command is on the card, and only that command runs |
| A crashed evaluation still allowed verdicts, and a killed one left no trace | An evaluation is on record before it starts. A verdict needs a number from one that finished with exit code 0 |
| A test could be judged against another threshold than the one on the card | The threshold can be frozen as a rule, and the tool gives the verdict |
| A statement in the claim could rest on a failed test without saying so | Every statement names its tests, and the kit writes the failures itself |
| `machine_checked` and higher passed after the word was typed | A status is earned with `burhan promote` |
| A line in the log could be edited or removed unseen | Each line carries the hash of the line before it. Someone who rewrites the log and the state together still leaves no trace |
| The "95%" interval missed the true value too often: on normal data it held 74% with 3 pairs and 80% with 3 runs per side | A t interval is the one to report. The bootstrap is a second opinion |
| An interval could come from a single run per side | It is refused: one run cannot show how much runs vary |
| Ten hypotheses could say the same thing in other words, or a refuted one could still carry the claim | Hypotheses are recorded and linked to their tests. A close one needs a reason, and a claim may not rest on a refuted one |
| "Treat the stuck part as its own run" had no limit and no record, and nothing kept a part's answer from passing for the parent's own measurement | A child run counts against limits for the whole tree, and its answer is only reported to the parent |
| Files were read in the encoding of the machine, so a card with Arabic or Urdu text broke on Windows | Every text file is read and written as UTF-8, and the tests fail on a call that leaves the encoding out |
| `git clean -fdx`, `git stash -a` or a `find` that deletes took the only copy of the sealed data along, and `git stash -u` took the record of the run | The hook refuses a clean-up that would take the vault or a record that git does not hold, and names a way to leave them out |
| The hook refused `cat data/train/labels.csv` because another `labels.csv` was sealed, and a commit message that named the file. Work that is stopped for nothing teaches people to switch the hook off | A command is refused when it reaches the sealed path itself. Text that is only shown or stored is no read, unless something on the line could run it |
| Two sealed files with the same content stopped the evaluation, a frozen script with a space in its name could not be frozen, and a file name that is not UTF-8 left the run half sealed | Each file opens under a name of its own, a name in backticks may hold spaces, and a name the record cannot hold is refused before anything is sealed |
| A checkout without the held-out data failed `burhan check`, so CI could not run it | `burhan check --without-data` warns about data that is not there and says that it was not checked. What is there is still compared |
| A claim was corrected after its review, and the page with the numbers filled in still showed the old text | `burhan check` compares `claim.rendered.md` with the claim, and `burhan promote` writes it again |
| An evaluation came out badly, nobody judged it, and after a rerun only the second one was judged. Nothing said so | An evaluation that was run again before every test was judged on it stands under "What failed" |
| `verdict S1 pass` was accepted on the number -33.33, where the test asked for at least 10 | Without a rule, the verdict, the check and the request put the number beside the words |
| A claim rose above `claimed` after a verifier said `partly`, and a second verifier's `confirmed` hid the first one's `refuted` | Only `confirmed` lifts a claim. Another answer stands until the text changes and is verified again |
| `metric.py`, which the frozen script imports, was changed after the freeze | What a frozen Python file imports from the run folder is frozen too. Other code that changed is recorded with the evaluation |
| The evaluation command read development data, and its result was claimed as held-out | When nothing names the sealed data, the freeze, the check and the request say so |
| A file that another program wrote during the evaluation counted as its output | The kit says "changed while it ran", and labels a number from a file that nothing frozen names |
| `git stash -u` took the run state away, and the next evaluation ran as number 1 | Evaluations are counted in the vault too, and the kit stops when the state knows of fewer |
| With `*.log` in `.gitignore`, a clone of a run failed its check | New logs end in `.txt` |
| A kill test had fired, and the claim stayed positive without a word | The check warns, and the request opens with it |
| An assumption was resolved with the words "common knowledge", and the verifier never saw it | The request lists every resolved assumption with its evidence |
| A claim rose above `claimed`, and gate G3 never ran | In a run with gates every status above `claimed` needs G3 |
