"""The frozen evaluation. Opens the held-out trials once and writes results.json."""
import json
import statistics

from estimators import K_BLOCKS, median_of_means, plain_mean

FOLDS = 4
data = json.load(open("data/heldout.json"))
out = {"k_blocks": K_BLOCKS, "trials_per_distribution": len(data["heavy"]), "folds": FOLDS}
for dist in ("heavy", "gauss"):
    e_mean = [abs(plain_mean(t)) for t in data[dist]]
    e_mom = [abs(median_of_means(t)) for t in data[dist]]
    size = len(e_mean) // FOLDS
    out[dist] = {
        "mean_error": statistics.fmean(e_mean),
        "mom_error": statistics.fmean(e_mom),
        "fold_mean_error": [statistics.fmean(e_mean[i * size:(i + 1) * size]) for i in range(FOLDS)],
        "fold_mom_error": [statistics.fmean(e_mom[i * size:(i + 1) * size]) for i in range(FOLDS)],
    }
    out[dist]["folds_where_mom_is_better"] = sum(
        m < p for m, p in zip(out[dist]["fold_mom_error"], out[dist]["fold_mean_error"]))
    print(dist, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in out[dist].items()})
json.dump(out, open("results.json", "w"), indent=1)
