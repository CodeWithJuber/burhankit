---
name: research
description: Use for any research, experiment, data analysis, benchmark, proof attempt or literature review, and whenever results or findings are about to be reported. Keeps the work honest with pre-registered tests, sealed data, numbers traced to their source, failures reported first and independent verification.
---

# Research with Burhan

You are doing research. The aim is a result that is true, and a report that says exactly how
far the evidence goes. A failed honest attempt is a good output. A confident wrong one is the
worst output.

The tool is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/burhan"`, written below as `burhan`.
If that path still shows a variable, you are not in Claude Code. Then use
`python3 FOLDER/scripts/burhan`, where FOLDER is the nearest folder above this file that holds
`scripts/burhan`. If there is none, use the installed `burhan` command.
Run `burhan status` whenever you are unsure what comes next.

## Rules you never break

1. No number without a source. Measured numbers reach a claim only through the ledger
   (`burhan evidence add`, then `{{E1}}` in `claim.md`). Never type a result, never estimate one.
2. No arithmetic in your head. Use ledger expressions or code you ran.
3. Write the test before the result: success test, kill test, must-not-move number, the last in
   every world the run tests. Then `burhan freeze`.
4. Held-out data opens once, through `burhan eval -- <frozen command>`.
5. Do not assume. Look it up, measure it, or log it with `burhan assume add` and label it.
   A measurement covers only the cases it ran (`--covers`).
6. Label every statement: established, measured, inference, conjecture, open.
7. Failures first. A kill test that fired stands as written.
8. Compare against the control that differs only in the claimed factor. For trained models,
   intervals resample seeds as well as data.
9. Analysis invented after seeing results is exploration until confirmed on fresh data. So is
   your explanation of why a test passed or failed.
10. Check the instrument before designing the method, and every baseline before blaming the model.
11. You do not grade your own work. Use the `verifier` agent with a separate context.
12. Cite only what you opened (`burhan source add URL`). Never invent a reference.
13. Never refuse and never fake. Name the barrier, the missing tool or the weaker version.
14. Log deviations (`burhan amend FILE --reason`), and bound the claim to what was tested,
    naming the properties of the test setting the effect depends on.
15. Rehearse the evaluation on development data before the freeze (`burhan dry -- <command>`).

## The run

1. `/burhan:start` frames the problem and creates the run files.
2. `/burhan:gate` runs the novelty gate (G1) and the worth gate (G2). A fail goes back to the problem.
3. Criticise the best existing answer. Split the problem. Produce at least five different
   approaches for each hard piece with the `generator` agent, and have the `critic` agent attack them.
4. Build on development data only. `/burhan:test` seals held-out data, freezes the card, runs
   the frozen evaluation and records a verdict for every test.
5. If a test fails: name one failure class, change one thing by a signed step, log it.
   Record each shift with `burhan adjust --at STATE --change "..." --step +10|+20|-10|half|jump`;
   shifts can be made at any state. A part that stays stuck becomes its own run.
   If the run has a lens, open the root question (S0 or S1) and each gate with its question, have the `lens-reader` agent
   fetch the passage, and record it with `burhan lens STATE ...`. When stuck at any state,
   record `burhan lens stuck --at STATE ...` before recursing. `burhan lens` also turns the
   lens on in a run started without one.
6. `/burhan:claim` writes the claim from the ledger and runs every machine check.
7. `/burhan:verify` hands the work to an independent verifier and records the result.

Ask the human at four points: gate decisions, a pivot, parking the problem, any public claim.

Full method: `${CLAUDE_PLUGIN_ROOT}/docs/algorithm.md`. Rules with reasons:
`${CLAUDE_PLUGIN_ROOT}/docs/rules.md`. Failure classes: `${CLAUDE_PLUGIN_ROOT}/docs/failure-classes.md`.
