---
name: gate
description: Run a Burhan gate. G1 asks whether the question is new, G2 whether it is worth a top-tier result, G3 whether the finished work may be claimed.
---

# Gates

The tool is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/burhan"`, written below as `burhan`.
If that path still shows a variable, you are not in Claude Code. Then use
`python3 FOLDER/scripts/burhan`, where FOLDER is the nearest folder above this file that holds
`scripts/burhan`. If there is none, use the installed `burhan` command.

## G1, novelty: unknown, or only unknown to me?

1. Search at least ten different ways (three in light mode): the obvious keywords, the
   mechanism under another name, the closest strong paper's citations and its newest
   competitors, neighbouring fields. Use the `librarian` agent if available.
2. Log every search as a row in `novelty.md`, including the ones that found nothing. Log each
   page you opened with `burhan source add URL`.
3. Decide: `known` or `variant` means go back to the problem. `open` or `new` passes.
   If coverage was limited, add `--provisional` and carry that word into the claim. When a row says
   `known`, `new` needs `--reason "..."`: why the question is new all the same.
4. `burhan gate g1 --verdict new|open|variant|known [--provisional] --note "..."`.

A search that finds nothing is not proof of novelty.

## G2, worth: is this the best use of the effort?

Give the candidates to the `critic` agent, which has not seen your reasoning and is not told
which you prefer. It scores each 0 to 2 on novelty, significance, generality, mechanism and
feasibility. Pass needs 7 or more with no zero on novelty or significance.

`burhan gate g2 --scores N,S,G,M,F --by critic --standard "what evidence a top claim needs"`.

A fail on either gate returns to the problem card. After five returns the kit stops the run until a
person decides: report the best candidates and what each lacks, then `burhan review request returns`.
Ask the human to confirm each gate decision. Never run `burhan review approve` or `reject` yourself.

## G3, before the claim

Search for prior work again and log it. Then `burhan gate g3`. It passes only if every machine
check holds, an independent verifier confirmed the claim and a fresh search is logged. No status
above `claimed` is reached without it.
