---
name: start
description: Start a Burhan research run in the current folder. Asks for the problem, budget and intention, creates the run files and drafts the problem card.
argument-hint: "[the research question]"
---

# Start a research run

The tool is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/burhan"`, written below as `burhan`.

1. Ask the person for three things if they were not given: the problem in their own words, the
   budget (time and compute), and the intention (why this problem). Do not invent the intention.
2. Pick the research type: `empirical`, `analysis`, `build`, `math` or `review`.
   Pick the mode: `full`, `light` (a quick loop with fewer searches), or `pilot` (practice on a
   known result; never presented as research).
3. Ask the person whether the run uses a lens (for example the Quranic lens); do not decide for
   them. Run `burhan init --type TYPE --mode MODE`, adding `--lens quranic` if they use it.
   A lens can also be turned on later, at any state, with `burhan lens`.
4. Fill `card.md` with the person: the question, the plain-words version, the gap measure, the
   strongest baseline and the control that differs only in the claimed factor. Leave the tests
   for after the gates if the question may still change, but they must be written before
   `burhan freeze`.
5. Log anything you are taking for granted with `burhan assume add "..."`.
6. Show the card to the person, then continue with `/burhan:gate`.
