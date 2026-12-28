# Lens log

One line at the root question, one at each gate the run passes, and one whenever the work is stuck.
The lens asks a question; the tests answer it. To work without it: `burhan init --lens none`.

Rules for this lens:

1. Quran text and tafsir come only from a canonical source tool, fetched at the time of use. Never from memory.
2. Name the translation and the tafsir. Quote exactly.
3. Label your own reflections as reflections. Give no religious rulings; send those to a scholar.
4. The Quran is read on its own terms. It is not bent to fit a current scientific result, and no
   "scientific miracle" is claimed. Results change; the lens gives direction and conduct.
5. An idea that came from reflection is tested like any other idea.
6. Record a line with `burhan lens STATE --passage ... --source ... --action ...`. Before a claim,
   `burhan check` asks for three kinds of line and no more:
   - the root question, S0 or S1. One of the two is enough;
   - each gate the run has passed: G1, G2, G3;
   - a stuck point, when a test failed or a `jump` was made: `burhan lens stuck --at STATE ...`
     with the R question, before the stuck part becomes its own run. It cannot be skipped.
   The other rows are there for when a question helps. Earlier versions asked for a line at every
   state, which invites lines written only to fill a row. A child question does not repeat the
   root line. (A run started with an earlier version still asks for every state.)
7. `--passage` takes a verse (`2:255`), a range (`96:1-5`), or a hadith collection and number. The
   tool checks that the verse exists. It does not check what a passage means, or a hadith's grading.
8. `--skip` takes a full sentence that is true of that state. Rows typed by hand into this file do
   not count.

The passages are the author's references, linked to a state by reflection. Fetch and read each
with a tafsir before using it. Recorded lines are appended below the reference rows.

| State | Lens question | Passage | Source (translation, tafsir) | The one action it led to |
| --- | --- | --- | --- | --- |
| S0 Frame | Why this problem? | 96:1-5, 3:191 | | |
| S1 Map | Who already knows? | 16:43, 18:60, 18:66 | | |
| G1 Novelty | Unknown, or only unknown to me? | 12:76 | | |
| G2 Worth | Am I following the best of what I heard? | 39:18, 3:191 | | |
| S2 Critique | Is this held only because it was inherited? | 2:170 | | |
| S3 Split | Right material, right order? | 18:95-96 | | |
| S4 Diverge | Where in creation is this already solved? | 67:19, 5:31, 29:20 | | |
| S5 Ladder | Is every step written? | 96:4 | | |
| S6 Test | Have I looked again, and again? | 67:3-4 | | |
| D Diagnose | Am I following guesswork? | 17:36, 53:28 | | |
| A Adjust | Am I striving properly? | 29:69, 94:5-6 | | |
| R Recurse, or stuck | Am I giving up hope? | 12:87 | | |
| Decide | Have I consulted? | 42:38 | | |
| S7 Combine | Does the whole hold against every attack? | 18:97 | | |
| S8 Verify | Did I check this report before believing it? | 49:6, 27:27, 2:260 | | |
| G3 Before the claim | Where is the proof? | 2:111 | | |
| S9 Claim | Am I claiming more than I know? | 17:85, 12:76 | | |
| S10 Hand off | Have I returned the trust? | 4:58 | | |
