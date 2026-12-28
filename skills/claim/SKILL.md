---
name: claim
description: Write the Burhan claim from the evidence ledger, with failures first and every statement labelled, then run the machine checks.
---

# Claim

The tool is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/burhan"`, written below as `burhan`.
If that path still shows a variable, you are not in Claude Code. Then use
`python3 FOLDER/scripts/burhan`, where FOLDER is the nearest folder above this file that holds
`scripts/burhan`. If there is none, use the installed `burhan` command.

1. `burhan evidence show` and confirm every number you want to state is in the ledger.
2. Write `claim.md`. Keep to the sections of its template: text above them or in another section is refused.
   - **What failed** comes first. `burhan failures` writes a line for every failed test and fired
     kill test. Say why each one failed under Inference.
   - **Claim**: one bounded statement. End it, and each statement under Measured, with the tests it
     rests on: `[tests: S1, K1]`. Numbers are `{{E1}}` or `{{E1:.1f}}`, never typed digits. A chosen
     number, such as a threshold, goes in with `burhan evidence add C1 --const 3`.
   - **Scope**: the conditions tested. A method pilot or a validation run says so here.
   - **Layers**: Established (with sources you opened and logged with `burhan source add`: links, arXiv
     numbers, DOIs), Measured, Inference, Conjecture, Open.
     Unresolved assumptions appear by id under Conjecture or Open.
   - **Given, not learned**, **Deviations and reruns** (every `D` id), and what a stronger
     claim would need.
3. Compare the claim with the problem card word by word. If it answers a weaker question than
   the card asked, say so.
4. Run `burhan check` and fix what it reports. Do not weaken a check to make it pass; change the
   claim. Then `burhan promote claimed` writes the status. Do not type it.
5. `burhan render` writes `claim.rendered.md` with the numbers filled in and their provenance.
6. The status rises above `claimed` only after `/burhan:verify`.
