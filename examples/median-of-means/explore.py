"""Development only: pick the number of blocks on dev data. Never reads the held-out file."""
import json
import statistics

from estimators import median_of_means, plain_mean

dev = json.load(open("data/dev.json"))
for dist in ("heavy", "gauss"):
    base = statistics.fmean(abs(plain_mean(t)) for t in dev[dist])
    print("%s: mean error %.4f" % (dist, base))
    for k in (5, 10, 25):
        err = statistics.fmean(abs(median_of_means(t, k)) for t in dev[dist])
        print("   k=%-2d median-of-means error %.4f  (%+.1f%% against the mean)" % (k, err, 100 * (err / base - 1)))
