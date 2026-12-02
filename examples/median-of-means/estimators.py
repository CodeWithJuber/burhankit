"""The two estimators compared in this example. Standard library only."""
import statistics

K_BLOCKS = 10  # chosen on development data by explore.py, before the card was frozen


def plain_mean(xs):
    return statistics.fmean(xs)


def median_of_means(xs, k=K_BLOCKS):
    """Split the sample into k blocks in order, average each block, take the median of the averages."""
    size = len(xs) // k
    return statistics.median(statistics.fmean(xs[i * size:(i + 1) * size]) for i in range(k))
