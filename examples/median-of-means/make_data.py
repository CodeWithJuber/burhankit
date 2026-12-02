"""Draw the development and held-out trials. The true centre of both distributions is 0."""
import json
import random

N, TRIALS, ALPHA = 50, 200, 1.5


def heavy(rng):
    """Symmetric heavy tail: finite mean, infinite variance."""
    return rng.choice((-1, 1)) * ((1.0 - rng.random()) ** (-1 / ALPHA) - 1)


def draw(seed):
    rng = random.Random(seed)
    return {"heavy": [[round(heavy(rng), 4) for _ in range(N)] for _ in range(TRIALS)],
            "gauss": [[round(rng.gauss(0, 1), 4) for _ in range(N)] for _ in range(TRIALS)]}


if __name__ == "__main__":
    for name, seed in (("dev", 1), ("heldout", 2)):
        with open("data/%s.json" % name, "w") as f:
            json.dump(draw(seed), f)
        print("wrote data/%s.json (seed %d)" % (name, seed))
