---
name: verify
description: Hand a finished Burhan run to an independent verifier with a separate context, then record the outcome and revise the claim.
---

# Verify

The tool is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/burhan"`, written below as `burhan`.
If that path still shows a variable, you are not in Claude Code. Then use
`python3 FOLDER/scripts/burhan`, where FOLDER is the nearest folder above this file that holds
`scripts/burhan`. If there is none, use the installed `burhan` command.

1. `burhan verify pack` writes `verification_request.md`. It lists the pre-registered verdicts
   with the failed ones first, the deviations, the open assumptions and the claimed numbers.
2. Launch the `verifier` agent in a fresh context (without named agents: a fresh agent told to
   follow `agents/verifier.md`), or give the request to a person. Give it the
   request file and the path to the run. Do not give it your reasoning, and do not say which
   outcome you hope for.
3. The verifier works on a copy, recomputes the numbers with its own code, retrains with a new
   seed where that is cheap, tests on fresh data, audits for leakage and unfair comparisons,
   and judges whether the interpretation follows from the numbers.
4. Save its report in the run folder. Then
   `burhan verify record --by NAME --result confirmed|partly|refuted --independent --report FILE`.
5. If the result is `confirmed`, search for prior work again, log it, and run `burhan gate g3`. Then
   `burhan promote machine_checked` raises the status. If it is `partly`
   or `refuted`, revise `claim.md` to what was confirmed and rerun
   `burhan check`. A changed claim needs a new
   verification. Another verifier's answer on the same text does not undo the first one.
   Numbers can be right while the story around them is wrong.
6. Run a verifier at the end of every run that ends in a claim, not after several runs.
