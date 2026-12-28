# Verification report, third round

Written by a separate agent with its own context, the same one as in rounds one and two. I did not build this run. I worked in copies. I fixed nothing. This report covers `claim.md` dated 01:25:02, sha256 starting 7a0974ca515b.

## What I ran
- Round one: the frozen command, my own metric code in exact fractions, `make_data.py` in an empty folder, `explore.py`, and fresh trials from my own generator (seed 794711). I wrote my predictions before the fresh draw.
- Round two: the frozen command and my metric code again, and 400,000 more fresh trials per distribution (seed 20262). `results.json` was byte for byte the same each time.
- Round three: I compared the new text with the old, line by line. I filled in every placeholder with my own code and compared the result with `claim.rendered.md`.
- Not repeated in round three: the evaluation, the recomputation and the fresh trials. Card, code, both data files, ledger and `results.json` have the same hashes as before, so I rely on the earlier runs.

All fresh trials are my own extra check, not part of the run.

## Numbers
| What | Claimed | Mine, held-out | My extra check, 2 million trials per distribution |
| --- | --- | --- | --- |
| Heavy, errors (mean, median-of-means) | 0.778, 0.255 | 0.7779, 0.2547 | 0.759, 0.250 |
| Heavy, reduction | 67.3% | 67.25% (95% interval 53.7 to 76.3) | 67.1% |
| Heavy folds won | 4 of 4 | 4 of 4 | not applicable |
| Gaussian, errors (mean, median-of-means) | 0.1167, 0.1369 | 0.1167, 0.1369 | 0.1128, 0.1326 |
| Gaussian, cost | 17.4% | 17.35% (95% interval 7.6 to 28.1) | 17.6% |
| Gaussian folds won | 0 of 4 | 0 of 4 | not applicable |

One fresh run of the original size gave a 55.7% reduction, 4 of 4 folds and a 20.4% cost. All four verdicts were the same.
In 10,000 fresh runs of that size the reduction ranged from 53% to 81% (95% range). S1 passed 99.5%, K1 always, M1 5.8%, P1 86.7%.

## Statements changed in this round
- "The plain mean did better on Gaussian data. On heavy tails it is a weak rival": CONFIRMED. The mean won all 4 Gaussian folds. The second sentence rests on my extra check: with 10% cut from each end, a trimmed mean had 79% lower error than the mean on heavy tails and cost 3% on Gaussian data.
- A3, other shapes and skew: CONFIRMED as recorded in the run, in the request and under Open. See new problem E.
- "`explore.py` compares several on development data, but its output was not saved": CONFIRMED. It compares 5, 10 and 25 blocks. My rerun gave 66%, 78% and 85% lower error on heavy tails, and a cost of 17.9%, 18.1% and 20.3%.
- `claim.rendered.md`: CONFIRMED. It has the text of the current `claim.md`, and all 14 numbers in its table are right.

## Unchanged statements, checked in earlier rounds
- Claim (S1, K1), Measured (P1), the failed 10% limit, and the replication note: CONFIRMED. M1 is reported fairly and first.
- Reason for the gain: supported. The 10% of fresh trials with the largest single values carry 67% of it. "A few extreme trials can carry it" is right: without the 5 held-out trials where the mean did worst, 67.3% falls to 50.6%.
- More than 10 blocks: still a conjecture. My extra check agrees at 12, 16, 20, 25 and 50 blocks. On the 200 held-out trials 12 blocks cost slightly less than 10 (16.5%), which is within noise.
- What it says about my report (intervals, trimmed mean) is right. Both rest on my work alone. Nobody else has checked them.

## Eight checks
Clean rerun PASS. Independent replication PASS. Robustness PASS inside the stated scope only. Leakage PASS. Rival explanations PASS. Scope PASS. Statement fidelity PASS. A person could explain it PASS. The first five rest on the earlier rounds.

## Problems
- Settled: 1, 3, 4 and 5 from round one. A (old rendered page), B ("best estimator") and C (A2 record) from round two.
- 10, settled for now. `README.md` is still out of the folder. Check its status line when it comes back.
- 2, in part. The missing interval is admitted under Open. The claim line itself still gives 67.3% with no warning beside it.
- 6, in part. The missing output is now admitted. There is still no rule for choosing 10, and `estimators.py` is dated just before `dev.json`.
- 7, in part. "Textbook result" still has no source, `novelty.md` is empty and no gate is recorded.
- 8, remains. The text has changed several times since its promotion to "claimed" at 01:15:42. The log shows new packs, not what changed. The claim does not say it was revised after a check.
- 9, remains. The held-out file lay unsealed for about 8 seconds, with its seed and generator in the folder. No sign of misuse.
- 11, remains. `estimators.py` line 13 and `evaluate.py` line 14 silently drop leftovers. No effect here.
- D, new and small. Open asks how the block count was chosen. "Given, not learned" still states as fact that it was picked on development data.
- E, new and small. A2 and A3 are listed as open, but my extra check already speaks against both. At the same tail index a Student t gives 57% and a one-sided tail 1%. Tail index 3 gives 19%. The claim cites my check for other points but not for this one.

## Closing
The numbers are trustworthy and the tested claim follows from them. The biggest weakness is unchanged: the headline size belongs to one symmetric simulated distribution and leans on a few extreme trials.

Verdict: confirmed
