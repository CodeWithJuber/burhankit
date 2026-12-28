# The algorithm

Burhan implements the Universal Research Algorithm (URA), version 2.4. It is a state machine an
AI agent, or a person, can follow on any research problem. Each state writes a file, so a new
agent can resume from the files alone. If something is not in the files, it did not happen.

## In one page

![Full URA v2.4 flowchart showing both research loops, the five-return stop, per-piece exit conditions, independent review, the final claim gate, and the Q Lens band that opens every state and every stuck point.](../assets/diagrams/02-research-flow.webp)

```
URA(problem P, budget B, depth d = 0):
  every state below opens with its question; with a lens, LENS(state) too (see lens.md)
  repeat:                                        the problem-choice loop
     S0 FRAME      problem card: question, gap measure G, strongest baseline, tests
     S1 MAP        past attempts, similar solved cases, analogues in nature, tools
     G1 NOVELTY    is it new or still open?            no: back to S0
     G2 WORTH      potential score of 7 or more?       no: back to S0
     after 5 returns: report the best candidates and what each lacks; stop
  until both gates pass, or the run is labelled a METHOD PILOT
  S2 CRITIQUE   reproduce the baseline; table of its premises; find the load-bearing one
  S3 SPLIT      pieces, their order, the cheapest decisive test for each
  S4 DIVERGE    5 or more different approaches per hard piece
  for each piece:
     keep several candidates alive, and keep them different
     repeat:
        S5 LADDER   plain idea -> first maths -> fit to data -> theory or proof -> algorithm
        S6 TEST     rehearse, freeze, evaluate once: success, kill, must-not-move; errors split by event
        if the gap is closed: leave the loop
        D  DIAGNOSE  name one failure class; a perfect result is checked for an artefact first
        A  ADJUST    change one thing by a signed step: +10, +20; reverse -10; halve; planned jump
        if the same class appears twice, or the steps are used up:
           R  RECURSE  result = URA(stuck part, B/2, d+1)
     until the gap is closed, or the kill test fires, or the budget is spent
  S7 COMBINE    test the whole, not the pieces
  S8 VERIFY     separate context or person; eight checks; status level
  G3 BEFORE THE CLAIM   still new after a fresh search? evidence at the standard set at G2?
  S9 CLAIM      failures first; bounded claim; layers; given-not-learned; what remains
  S10 HAND OFF  files a new agent can resume from, or PARK with a condition to resume
  return SOLVED | BLOCKED | PARKED | REFRAMED
```

## States

Every state opens with one question. The question is useful with or without a lens; see
[lens.md](lens.md) for the passage attached to each (on by default; `--lens none` turns it off).

| State | Question it opens with | What it does | What it writes |
| --- | --- | --- | --- |
| S0 Frame | Why this problem? | States the problem a layman could repeat, the exact question, the gap measure, the strongest baseline and the tests | `card.md` |
| S1 Map | Who already knows? | Finds past attempts and the barrier each hit, five similar solved cases from any field, tools | `novelty.md`, sources |
| G1 Novelty | Unknown, or only unknown to me? | At least ten searches, each logged. Known or variant goes back to S0 | gate record |
| G2 Worth | Is this the best use of the effort? | A critic scores novelty, significance, generality, mechanism, feasibility, 0 to 2 each | gate record |
| S2 Critique | Is this view held only because it was inherited? | Reproduces the baseline; tags each premise FACT, CONVENTION or GUESS; names the load-bearing one | assumptions |
| S3 Split | Right material, right order? | Breaks the problem into pieces with the cheapest decisive test first | piece list |
| S4 Diverge | Where is this already solved? | Several different approaches per piece by named moves; duplicates removed; a bridge contract for every idea borrowed from another field or from nature | candidate list |
| S5 Ladder | Is every step written? | Climbs: plain idea, first maths, fit to data, theory or proof, algorithm | ladder record |
| S6 Test | Have I looked again, and again? | Frozen evaluation on sealed data, once; verdict per test; error split by event | verdicts, ledger |
| D Diagnose | Am I asserting what I do not know? | Names one of the [failure classes](failure-classes.md) and its first check | failure ledger |
| A Adjust | Am I striving properly? | Changes one dimension by a signed step and logs gap before and after | attempt log (`burhan adjust`) |
| R Recurse | Am I giving up hope? | Treats the stuck part as a new run with half the budget | recursion tree |
| Decide | Have I consulted? | Persist, pivot the method, pivot the problem, park or stop. A human decides | decision |
| S7 Combine | Does the whole hold against every attack? | Tests the assembled whole | results |
| S8 Verify | Did I check this report before believing it? | A separate verifier reruns and attacks the work | verifier report |
| G3 Before the claim | Where is the proof? | Fresh novelty search; all machine checks; verification recorded | gate record |
| S9 Claim | Am I claiming more than I know? | Failures first, bounded claim, layers, what was given | `claim.md` |
| S10 Hand off | Have I returned the trust? | Leaves code, data, failures and state so another can resume | the run folder |

## The gates

![Novelty and worth can return to framing. The last gate requires fresh prior-work search, evidence, and independent verification.](../assets/diagrams/13-gate-decisions.webp)

**G1, novelty.** Search at least ten ways and log the closest works. A search that finds
nothing is not proof of novelty. If coverage was limited, the verdict is provisional and the
claim says so. Chase the nearest strong paper's citations and newest competitors, not only
keywords.

**G2, worth.** A critic that did not generate the idea scores it 0 to 2 on novelty,
significance, generality, mechanism and feasibility. Pass needs 7 or more, with no zero on
novelty or significance. The critic also writes down what evidence a top claim would need;
G3 holds the work to that.

**G3, before the claim.** Is it still new after a fresh search? Does the evidence meet the
standard written at G2? Has a separate verifier checked it?

**Method pilot.** A run that practises the method on a known result may skip G1 and G2. It is
labelled a method pilot everywhere and never presented as research.

## S5 and S6: explore, then confirm

![Rehearse on development data with the holdout sealed. Fix a failed rehearsal or freeze a clean one, evaluate once, and record all verdicts.](../assets/diagrams/03-frozen-evaluation.webp)

Exploration is free: try things on development data, look at anything. Confirmation is strict:
the tests are written, the card and evaluation are frozen, the held-out data is sealed, and the
evaluation runs once. Never let the strictness strangle exploration, and never let exploration
leak into confirmation.

Rules for the test, each learned from a run that went wrong:

- The success test names the strongest baseline, and the control that differs only in the
  claimed factor.
- A kill test is measured where the mechanism acts, not on a number that mixes several effects.
- A must-not-move number is on every card.
- A method that changes two things gets its ablation planned on the card.
- Split every error by event or regime before choosing a fix.
- Check conservation laws and symmetries where they exist. Report spread across seeds.
- A perfect result is checked for an artefact first.
- Measure the ground truth against a finer version of itself before blaming the model.
- A named condition (a speed, a size, a regime) must hold through the whole test.
- An analysis designed after the data was opened is confirmed on fresh data, with the
  prediction written first.

## A: adjust by signed steps

![Signed adjustments keep a gain, reverse the first miss, and halve subsequent misses. Stalled trials switch candidate or return to critique or recursion.](../assets/diagrams/04-diagnose-adjust-recurse.webp)

```
ADJUST(approach, gap G):
  pick ONE dimension to change: data, model, premise, tool, objective or representation
  step = +10%
  loop:
    change that one dimension by step; run the smallest test
    log (dimension, signed step, G before, G after)
    if G improved:        keep the change; step = step + sign(step) * 10%   +10, +20, +30 or -10, -20
    else if first miss:   undo; step = -10%            try the other direction
    else:                 undo; step = step / 2        both directions missed: look closer
    if |step| is under 2% and the last 4 tries gained nothing:
       if untried candidates from S4 remain: planned jump to the one most different
       else: class the failure as structural; go to S2, or to R
```

`sign(step)` keeps a growing step in the direction that is working. Written as `step + 10%`,
a gain after the reverse step would turn -10% into 0%, which changes nothing.

**What 10% means.** The author's definition (20 December 2026, see `lessons.md`): a step
turns your own thinking, measured against one full turn of 360°. A 10% step turns it 36°,
20% turns it 72°, and -10% turns it 36° back. Write in `--change` what the turn was. The kit
records the step; it cannot measure the angle.

**When the thing is not a number.** The URA document adds a practical reading.
Many research choices are not numbers.
Read 10% as the smallest change that still means something: swap one component, relax one
constraint, change one premise in the assumption table, add one source of data. Read 20% as
two such changes, allowed only after one of them helped. The percentages are a discipline for
moving in small, signed, recorded steps. They are not a physical quantity.

- Stacking two changes that each helped is allowed as the +20% step, with their interaction
  logged as untested.
- A change is dropped only after its reverse step and its half-size step have been tried, or
  the reason for stopping is logged.
- A planned jump goes to a candidate written down at S4, for a stated reason, and keeps the
  best result so far. It is not a random restart.
- A shift can be made and recorded at any state (`burhan adjust --at STATE`), not only after
  a failed test. The author's own words give the steps +10, +20 and so on, and -10 when the
  direction is wrong; halving and the planned jump come from the URA document.
- When stuck, and the run has a lens, record `burhan lens stuck --at STATE` before recursing.

## R: recurse inside limits

`burhan child start "QUESTION" --for S1` gives the stuck part a run of its own, with its own card, sealed data,
evaluation and claim. The root run holds the limits for the whole tree: three levels, eight questions and, when
set, a number of hours. A child gets half of the time that is left. A question that is close to one already asked
in the tree is refused.

At a limit, answer with what is known, weaken the claim, or park the question. Only a person raises a limit.

What a child finds comes back as reported material. It passes no test of its parent, and the parent evaluates
again. Details: [cli.md](cli.md#child-runs).

Evidence behind this rule: halving and the planned jump came from a toy test in the source
document (two-variable functions, 1,000 starts). It shows the logic of the rule, not how often
it works in real research, and its script is not in this repository.

## Tools for each step

Name the bottleneck of the step, pick the tool built for it, and write the choice and the
reason in the run files so a later agent can challenge it. Before any problem is called hard
or parked, the tool choice for the failing step is challenged once. A tool limit is failure
class 9. Ready-made, open-source tools come first; build only the part nothing else covers.

## S8: the eight checks

![Package failures and evidence, run eight checks with a separate verifier, record the outcome, and take the final claim gate.](../assets/diagrams/06-independent-verification.webp)

1. Clean rerun from scratch.
2. Independent replication: another context, another seed, fresh data.
3. Robustness across conditions and seeds.
4. Leakage: nothing reads held-out data, future states or the answer.
5. Rival explanations, each with the observation that separates it.
6. Scope: the claim is limited to what was tested.
7. Statement fidelity: the claim against the problem card, word by word.
8. Human understanding: can a person explain why the result holds?

The verifier receives every pre-registered verdict, failed ones first. It runs at the end of
every run that ends in a claim.

## Labels

![The five evidence layers and the review status ladder from draft to accepted.](../assets/diagrams/15-claim-labels-and-status.webp)

**Evidence layer** says what kind of statement it is: established (known before, with a source
you opened), measured (this run, through the ledger), inference (follows by reasoning),
conjecture (new, untested), open (unknown, with what would settle it).

**Status level** says how far it has been checked:
`draft`, `claimed`, `machine_checked`, `independently_checked`, `human_explained`,
`peer_reviewed`, `accepted`. Without a separate verifier a claim stays at `claimed`.

## End states

SOLVED: the gap is closed and verified. BLOCKED: a named barrier, with what it rules out.
PARKED: stopped, with the condition that would restart it. REFRAMED: the question changed, and
the new card says why.

## Never refuse, never fake

If the problem looks unsolvable, return one of: a named barrier and what it rules out; a
missing tool; missing data; a weaker version with its first test; a park note with a restart
condition. Cite only what you opened. Report only numbers you computed. Call something a proof
only if it was checked.

## Roles

Generator proposes and does not judge. Critic sees outputs only and attacks them. Verifier
reruns from the files alone and fixes nothing. Librarian retrieves and never invents. Each has
a prompt in [`agents/`](../agents). Ideas go to the critic and results to the verifier, each
in a separate context, and neither is told which answer is hoped for.

## Modes

Full: everything above. Light: a card with an automatic evaluator, three past attempts and
three similar cases, ten candidates with five kept different, the test loop, a separate
verifier. Pilot: practice on a known result, labelled as such.

**Always run a baseline.** Beside every run, run the plainest alternative with the same
evaluator and the same budget: the best of N independent one-shot attempts. If the algorithm
does not beat it on your problem, remove states, starting inside the loop. This is how the
algorithm is kept honest about itself.

## Where the human decides

Gate decisions, a pivot, parking the problem, and any public claim.
