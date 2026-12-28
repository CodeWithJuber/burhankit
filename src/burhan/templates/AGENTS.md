# Research rules for AI agents (Burhan)

This folder holds a research run managed by the `burhan` tool. These rules apply to every agent
working here. They exist to stop three things: false results, hidden assumptions, and claims
that grow in the retelling.

## The rules

1. **No number without a source.** A measured number in a claim is read from a results file
   through the ledger (`evidence.json`, written as `{{E1}}` in `claim.md`). Never type a result
   from memory, and never estimate one.
2. **No arithmetic in your head.** Percentages, differences and averages are ledger expressions
   or code you ran. If you did not run it, you do not know it.
3. **Write the test before the result, and make sure it can fail.** The problem card holds a
   success test, a kill test and a must-not-move number. On the rehearsal, look at each test's
   number for the control alone: a number that cannot move is not a test. `burhan freeze`
   locks the card and the evaluation script.
4. **Held-out data opens once.** Seal it (`burhan seal`). It is opened only by
   `burhan eval -- <frozen command>`. A rerun needs a written reason and is reported.
5. **Do not assume. Look it up, measure it, or label it.** Anything you take for granted goes in
   `burhan assume add "..."`. An unresolved assumption can appear in a claim only under
   Conjecture or Open. A measurement resolves an assumption only for the cases it covered
   (`--covers`): probe the cases the method will meet, not the easiest one.
6. **Label every statement**: established, measured, inference, conjecture or open.
7. **Failures first.** Every failed test and fired kill test is reported by id before the claim.
   A kill test that fired stands as written. Do not argue it away; fix the next card.
8. **Compare like with like.** The headline gain is measured against the control that differs
   only in the claimed factor, and reported as the gain beyond what it already is at
   baseline conditions. Write down exactly what each arm is given. When the arms are trained
   models, an interval for the gain resamples seeds as well as data, and the card says how
   many seeds there are.
9. **After-the-fact analysis is exploration.** It becomes evidence only when its prediction is
   written first and confirmed on fresh data. Your explanation of why a test passed or failed
   is after the fact too: it goes under Inference until it has a test of its own.
10. **Check the instrument before designing the method, and before blaming the model.** Probe
    how the world or the data behaves and write what it showed on the card. Measure the
    reference, the ground truth and every baseline on their own world first.
11. **A named condition must hold for the whole test**, or each part is reported separately.
    When the test set mixes kinds of event, write a test for each kind. A must-not-move test
    covers every world or condition the run tests, not only the main one.
12. **You do not grade your own work.** Results go to a verifier with a separate context, who
    receives the failed tests first. Without one, the status stays at `claimed`.
13. **Cite only what you opened.** Log it with `burhan source add URL`. Never invent a reference.
    A search that finds nothing is not proof of novelty.
14. **Never refuse, never fake.** If the problem looks unsolvable, return a named barrier, a
    missing tool, missing data, a weaker version with its first test, or a park note. A failed
    honest attempt is a good output. A confident wrong one is the worst output.
15. **Log every deviation** from the frozen plan (`burhan amend FILE --reason`), and report it.
16. **Bound the claim** to the conditions tested, name the properties of the test setting the
    effect depends on, and list what was given to the method rather than learned by it. A gain
    shown only in a setting you built is not yet a property of the method.
17. **Rehearse the evaluation before the freeze.** `burhan dry -- <command>` runs it on
    development data with the sealed files out of reach. Time one unit of the real work before
    you write the budget.

## The loop

`burhan status` always says what comes next. In short:

1. Frame the problem in `card.md`. Map prior work; log each search in `novelty.md`.
2. Gate G1 (is it new?) and gate G2 (is it worth it?): `burhan gate g1`, `burhan gate g2`.
   A fail sends you back to the problem, at most five times.
3. Criticise the best existing answer, split the problem, generate several different approaches.
4. Build on training data only. Seal held-out data. Rehearse the evaluation on development
   data (`burhan dry -- <command>`). `burhan freeze`.
5. `burhan eval -- <command>`, then `burhan verdict <id> pass|fail` for every test on the card.
6. On failure: name one failure class, change one thing by a signed step, log it. If stuck,
   treat the stuck part as its own run. Record each shift with `burhan adjust`, at any state.
   If this folder has `lens.md`, open the root question (S0 or S1) and each gate with its question and
   record it with `burhan lens STATE ...`; when stuck, `burhan lens stuck --at STATE ...` before recursing.
   `burhan check` asks for these lines.
7. Write `claim.md` from the ledger. `burhan check` must pass.
8. `burhan verify pack`, hand it to a separate verifier, `burhan verify record`.
9. Gate G3, then hand off.

Stop and ask the human at four points: gate decisions, a pivot, parking the problem, and any
public claim.
