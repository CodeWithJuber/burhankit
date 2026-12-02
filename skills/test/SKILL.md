---
name: test
description: Freeze the Burhan problem card, seal held-out data, run the frozen evaluation once and record a verdict for every pre-registered test.
---

# Test

The tool is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/burhan"`, written below as `burhan`.

1. Finish the Tests section of `card.md` before any held-out result exists:
   - `S1` success test against the strongest baseline, with its threshold.
   - `K1` kill test, measured where the mechanism acts, not on a number that mixes several effects.
   - `M1` a number the change should leave alone.
   - `P1...` predictions that could fail.
   If the method changes more than one thing, plan the ablation or the factorial now.
2. Write the evaluation script. Name it under Frozen files. Check every reference and baseline
   on its own world first: the ground truth against a finer version of itself, each baseline
   scoring what it should.
3. `burhan seal <held-out files>`, then `burhan freeze`.
4. `burhan eval -- <command that runs the frozen script>`. It opens the sealed data once.
5. Put the numbers in the ledger: `burhan evidence add E1 --source results.json#key.path`,
   and derived numbers as `--expr "100 * (1 - E1 / E2)"`.
6. `burhan verdict <id> pass|fail --evidence E1,E2` for every test. For a kill test, `pass`
   means it did not fire. A verdict follows the card as written, even when you now think the
   test was badly chosen. Say so in the claim and fix the next card.
7. Split errors by event or regime before choosing any fix. Use
   `burhan stats compare --a ... --b ...` to see whether a gap exceeds the spread across seeds.

To change a frozen file after freeze: `burhan amend FILE --reason "..."`. It is logged and the
claim must report it. To run the evaluation again: `burhan eval --reason "..." -- <command>`.
