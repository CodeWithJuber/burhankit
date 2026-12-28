# The lens

A lens is a layer that is on by default and can be turned off. It has one question for every state, about conduct, not
technique: why this problem, who already knows, where is the proof, am I claiming more than I
know. The questions stand on their own and are listed in [algorithm.md](algorithm.md). A lens
ties each question to a text the researcher holds to, and keeps a one-line log of what the
question changed.

The lens never decides a test or a gate. A run with a lens must record that the lens was
used: `burhan check` asks for a lens line (or a full sentence that says why it was skipped) at the
root question (S0 or S1), at each gate the run has passed, and for a stuck point whenever a test
failed or a `jump` was made. Child questions do not repeat it: that made eleven or more lines for one run, and a line written
only to pass a check changes nothing. At any other state a line is welcome. A run started with `--lens none`
is checked without these lines, and `burhan lens` can turn the lens on at any state, for example
the first time the work is stuck. The check sees that a line was recorded, with a passage, a
named source and an action, and that the reference exists: `2:300` is refused, because surah 2 has
286 verses. It cannot see whether the text was fetched, so that stays a rule
for the agent.

## The Quranic lens

![Describe a situation, find and read passages with a named translation and tafsir, then log a reflection. Any research idea follows the usual tests.](../assets/diagrams/09-quranic-lens.webp)

The author of this kit works with the Quran as his lens. `burhan init` adds `lens.md` to
the run by default; `burhan init --lens none` leaves it out. The name of the kit comes from it: burhan means proof. In
[2:111](https://quran.com/2:111) the phrase is هَاتُوا۟ بُرْهَـٰنَكُمْ, which Abdel Haleem's
translation renders "Produce your evidence, if you are telling the truth."

### Rules for using it

1. Text and commentary are fetched from a canonical source at the time of use, with the
   translation and the tafsir named. Nothing is quoted from memory.
2. Reflections are labelled as reflections. No rulings are given; those go to a scholar.
3. The Quran is read on its own terms. It is not bent to fit a current scientific result,
   because results change, and no "scientific miracle" is claimed. A scientific result is not
   offered as proof of the text, and the text is not offered as proof of a result.
4. The lens gives direction and conduct. The tests decide what is true of the experiment.
5. An idea that came from reflection goes to S4 and is tested like any other.

### The procedure

The lens is called at the root question and at each gate, and again whenever the work is stuck, at any
state, before the stuck part becomes its own run. In the lens log, write the state, or
`stuck at <state>`.

```
LENS(state, situation):
  1. Write the situation in one plain sentence.
  2. Search for that situation. Shortlist at most 5 passages.
  3. Fetch the Arabic, one named translation and at least one named tafsir for each.
  4. Direct pass: is there a command or prohibition that applies as it stands?
  5. Indirect pass: is there a story with the same shape of situation?
  6. Write ONE output in the lens log: a new framing, a missing check,
     a decision with its reason, or patience with a named next action.
  7. Label every reflection. Send any question of ruling to a scholar.
```

### The passages the author attaches to each state

These are references only. Read each one at its link, with a tafsir, before using it. Linking
a passage to a research step is the author's reflection, not a statement of what the passage
means.

| State | Question | Passage |
| --- | --- | --- |
| S0 Frame | Why this problem? | [96:1-5](https://quran.com/96:1-5), [3:191](https://quran.com/3:191) |
| S1 Map | Who already knows? | [16:43](https://quran.com/16:43), [18:60](https://quran.com/18:60), [18:66](https://quran.com/18:66) |
| G1 Novelty | Unknown, or only unknown to me? | [12:76](https://quran.com/12:76) |
| G2 Worth | Am I following the best of what I heard? | [39:18](https://quran.com/39:18), [3:191](https://quran.com/3:191) |
| S2 Critique | Is this held only because it was inherited? | [2:170](https://quran.com/2:170) |
| S3 Split | Right material, right order? | [18:95-96](https://quran.com/18:95-96) |
| S4 Diverge | Where in creation is this already solved? | [67:19](https://quran.com/67:19), [5:31](https://quran.com/5:31), [29:20](https://quran.com/29:20) |
| S5 Ladder | Is every step written? | [96:4](https://quran.com/96:4) |
| S6 Test | Have I looked again, and again? | [67:3-4](https://quran.com/67:3-4) |
| D Diagnose | Am I following guesswork? | [17:36](https://quran.com/17:36), [53:28](https://quran.com/53:28) |
| A Adjust | Am I striving properly? | [29:69](https://quran.com/29:69), [94:5-6](https://quran.com/94:5-6) |
| R Recurse, or stuck at any state | Am I giving up hope? | [12:87](https://quran.com/12:87) |
| Decide | Have I consulted? | [42:38](https://quran.com/42:38) |
| S7 Combine | Does the whole hold against every attack? | [18:97](https://quran.com/18:97) |
| S8 Verify | Did I check this report before believing it? | [49:6](https://quran.com/49:6), [27:27](https://quran.com/27:27), [2:260](https://quran.com/2:260) |
| G3 Before the claim | Where is the proof? | [2:111](https://quran.com/2:111) |
| S9 Claim | Am I claiming more than I know? | [17:85](https://quran.com/17:85), [12:76](https://quran.com/12:76) |
| S10 Hand off | Have I returned the trust? | [4:58](https://quran.com/4:58) |

*Note: this reflection incorporates reasoning beyond the fetched canonical text and does not
constitute a scholarly ruling or opinion from quran.ai, quran.com, or quran.foundation.*

*Grounded with quran.ai: fetch_quran(2:111, ar-uthmani-hafs), fetch_translation(2:111, en-abdel-haleem).*

## Writing your own lens

Add a file `src/burhan/templates/lens_<name>.md` with your rules and an empty log table, and a
row per state in a table like the one above. Keep the three properties that make a lens safe:
the text is fetched and quoted exactly, reflection is labelled, and the lens never decides a
test.
