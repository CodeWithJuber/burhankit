---
name: test
description: Freeze the Burhan problem card, seal held-out data, run the frozen evaluation once and record a verdict for every pre-registered test.
---

# Test

The tool is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/burhan"`, written below as `burhan`.
If that path still shows a variable, you are not in Claude Code. Then use
`python3 FOLDER/scripts/burhan`, where FOLDER is the nearest folder above this file that holds
`scripts/burhan`. If there is none, use the installed `burhan` command.

1. Before designing anything, probe the instrument: how does the world, the data or the
   baseline actually behave? Write what it showed on the card. A method built for an assumed
   world is the most expensive mistake to find late.
2. Finish the Tests section of `card.md` before any held-out result exists:
   - `S1` success test against the strongest baseline, with its threshold.
   - `K1` kill test, measured where the mechanism acts, not on a number that mixes several effects.
   - `M1` a number the change should leave alone.
   - `P1...` predictions that could fail.
   A test may end with its threshold as a rule on ledger ids, like `{pass if E3 >= 10}`. The tool
   then gives the verdict. Say in the test what `E3` is.
   If the method changes more than one thing, plan the ablation or the factorial now.
3. Write the evaluation script. Name it under Frozen files, and write the one command that runs
   it under Evaluation command. Check every reference and baseline
   on its own world first: the ground truth against a finer version of itself, each baseline
   scoring what it should.
4. `burhan seal FILES`. Then rehearse: `burhan dry -- COMMAND`, the evaluation command with its
   data arguments pointed at development data. Sealed files are out of reach while it runs. Fix what breaks
   and rehearse again. On the rehearsal output, check that every test can fail: look at its
   number for the control alone, and ask what value would make it pass or fail. If the test
   set mixes kinds of event, write a test for each kind. Find out which part of the model
   carries the error. Time one unit of the real work and write the budget from that. Cut
   scope now if you must, on the card, before the freeze.
5. If you record hypotheses, link their tests now: `burhan hypothesis add "..."`, then
   `burhan link S1 tests H1`. A test linked after the evaluation cannot support one. Then
   `burhan freeze`. It needs a clean rehearsal of the script as it now stands.
6. `burhan eval` runs the command on the card. It opens the sealed data once.
7. Put the numbers in the ledger: `burhan evidence add E1 --source results.json#key.path`,
   and derived numbers as `--expr "100 * (1 - E1 / E2)"`.
8. `burhan verdict ID pass|fail --evidence E1,E2` for every test. Leave out `pass|fail` when the
   test has a rule. For a kill test, `pass` means it did not fire. A verdict follows the card as written, even when you now think the
   test was badly chosen. Say so in the claim and fix the next card.
9. Split errors by event or regime before choosing any fix. Use
   `burhan stats compare --a ... --b ...` to see whether a gap exceeds the spread across seeds.
   Report `interval`, not the bootstrap. Add `--paired` when the seeds match.

To change a frozen file after freeze: `burhan amend FILE --reason "..."`. It is logged and the
claim must report it. To run the evaluation again: `burhan eval --reason "..."`.
After either one the old verdicts are stale: record them again.
