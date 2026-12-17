"""Stage 4: what the table says about crystal size, with its uncertainty.

Why this module exists: the question fixed in ``schema/ANALYSIS_PLAN.md`` before the
recipes were read is whether slower cooling goes with larger reported crystals. The
answer is a rank correlation between two coarse, skewed quantities, measured on few
points that come from different laboratories. This module computes it in the
plainest way that still reports its uncertainty: Spearman's rank correlation, a
bootstrap interval, and a permutation p-value, all with NumPy alone, so that every
step can be followed by hand.

The functions take plain lists and return plain numbers, and each is checked in the
tests on simulated data where the right answer is known.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np


def ranks(values: np.ndarray) -> np.ndarray:
    """Ranks from 1 to n, with tied values given the average of their ranks.

    Ties matter here: cooling rates of 1, 2 and 3 °C/h are reported by many papers.
    """
    values = np.asarray(values, dtype=float)
    order = np.argsort(values, kind="mergesort")
    ranked = np.empty(len(values))
    ranked[order] = np.arange(1, len(values) + 1)
    for value in np.unique(values):
        tied = values == value
        if tied.sum() > 1:
            ranked[tied] = ranked[tied].mean()
    return ranked


def spearman(x, y) -> float:
    """Spearman's rho: the ordinary (Pearson) correlation of the ranks."""
    rx, ry = ranks(x), ranks(y)
    rx, ry = rx - rx.mean(), ry - ry.mean()
    denominator = np.sqrt((rx ** 2).sum() * (ry ** 2).sum())
    return float((rx * ry).sum() / denominator) if denominator > 0 else float("nan")


def permutation_p(x, y, n: int = 10_000, seed: int = 0) -> float:
    """Two-sided p-value: how often shuffled pairs give a |rho| at least as large.

    Shuffling y against x destroys any link between them while keeping both sets of
    values, so the shuffled rhos show what chance alone produces with these data.
    The +1 in numerator and denominator counts the observed arrangement itself, so
    the p-value is never exactly zero.
    """
    rng = np.random.default_rng(seed)
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    observed = abs(spearman(x, y))
    rx = ranks(x)
    hits = 0
    for _ in range(n):
        shuffled = rng.permutation(y)
        hits += abs(_rho_from_ranks(rx, ranks(shuffled))) >= observed - 1e-12
    return (hits + 1) / (n + 1)


def _rho_from_ranks(rx: np.ndarray, ry: np.ndarray) -> float:
    a, b = rx - rx.mean(), ry - ry.mean()
    denominator = np.sqrt((a ** 2).sum() * (b ** 2).sum())
    return float((a * b).sum() / denominator) if denominator > 0 else 0.0


def bootstrap_interval(x, y, n: int = 10_000, seed: int = 0, level: float = 0.95) -> tuple[float, float]:
    """Percentile bootstrap interval for rho: resample the pairs with replacement.

    Each resample is a data set that could have been drawn instead of ours; the
    spread of rho across resamples estimates how much rho would change if it had.
    Resamples in which every x or every y is equal have no rho and are skipped.
    """
    rng = np.random.default_rng(seed)
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    values = []
    for _ in range(n):
        pick = rng.integers(0, len(x), len(x))
        if np.ptp(x[pick]) == 0 or np.ptp(y[pick]) == 0:
            continue
        values.append(spearman(x[pick], y[pick]))
    tail = (1 - level) / 2 * 100
    low, high = np.percentile(values, [tail, 100 - tail])
    return float(low), float(high)


@dataclass
class Result:
    n: int
    rho: float
    interval: tuple[float, float]
    p: float


def test_association(x, y, n: int = 10_000, seed: int = 0) -> Result:
    return Result(len(x), spearman(x, y), bootstrap_interval(x, y, n, seed), permutation_p(x, y, n, seed))


def distinct_recipes(rows: list[dict]) -> list[dict]:
    """Collapse records that describe the same recipe into one, keeping every paper.

    Rows are grouped on ``recipe_key``. A group keeps the largest size any of its rows
    reports, the paper that size comes from (``size_from``), and the union of the
    checks its rows failed. Filter the rows *before* collapsing (``primary_sample``),
    so that a size of the wrong kind cannot replace one of the right kind.
    """
    groups: dict[str, dict] = {}
    for row in rows:
        key = row["recipe_key"]
        size = float(row["largest_size_mm"]) if row.get("largest_size_mm") else None
        flags = set(filter(None, row.get("checks_failed", "").split(";")))
        if key not in groups:
            paper = row["arxiv_id"] or row.get("doi", "")
            groups[key] = dict(row, papers=[paper], n_papers=1, size_from=paper if size else "",
                               checks_failed=";".join(sorted(flags)))
            continue
        group = groups[key]
        group["papers"].append(row["arxiv_id"] or row.get("doi", ""))
        group["n_papers"] += 1
        group["checks_failed"] = ";".join(sorted(set(filter(None, group["checks_failed"].split(";"))) | flags))
        old = float(group["largest_size_mm"]) if group.get("largest_size_mm") else None
        if size is not None and (old is None or size > old):
            for column in ("largest_size_mm", "size_bound", "size_basis", "size_refers_to", "size_as_written"):
                group[column] = row.get(column, "")
            group["size_from"] = row["arxiv_id"] or row.get("doi", "")
    return list(groups.values())


def gives_programme(row: dict) -> bool:
    """True when a recipe states at least one number of its programme."""
    return any(row.get(c) for c in ("max_temperature_c", "slowest_rate_c_per_h", "final_temperature_c", "hold_time_h"))


def primary_sample(rows: list[dict], rate_column: str = "slowest_rate_c_per_h") -> list[dict]:
    """The records the primary question uses, as fixed in the analysis plan.

    Apply to records, then collapse with ``distinct_recipes``. Leaving out records
    flagged as implausible is not in the plan; it is listed among the deviations
    in notebook 04.
    """
    chosen = []
    for row in rows:
        if row["recipe_origin"] not in ("original", "modified_from_cited"):
            continue
        if row["family"] != "AV3Sb5" or row["method"] != "self_flux":
            continue
        if row["size_refers_to"] != "as_grown_crystal" or not row.get("largest_size_mm"):
            continue
        if not row.get(rate_column):
            continue
        flagged = set(filter(None, row.get("checks_failed", "").split(";")))
        if flagged & {"rate_implausible", "size_implausible", "max_temperature_implausible"}:
            continue
        chosen.append(row)
    return chosen


# --------------------------------------------------------------------------- design
# What would a controlled experiment need? These functions answer it by simulation,
# with the same test as the primary analysis (Spearman's rho, two sided permutation
# p value), so that the design and the analysis of the literature use one yardstick.


def null_rhos(x, n: int = 20_000, seed: int = 0) -> np.ndarray:
    """Spearman rho of the rates ``x`` against ``n`` random orderings of untied sizes.

    When the sizes have no ties their ranks are always 1 to N in some order, and
    shuffling them is the permutation test's chance model. The chance distribution
    therefore depends only on the rates, and one set of shuffles serves every
    simulated data set with those rates. This is the permutation test of
    ``permutation_p``, computed once instead of once per data set.
    """
    rng = np.random.default_rng(seed)
    rx = ranks(x)
    rx = rx - rx.mean()
    m = len(rx)
    ry = np.argsort(rng.random((n, m)), axis=1).astype(float) + 1.0
    ry -= ry.mean(axis=1, keepdims=True)
    denominator = np.sqrt((rx ** 2).sum() * (ry ** 2).sum(axis=1))
    with np.errstate(invalid="ignore", divide="ignore"):
        rho = (ry @ rx) / denominator
    return np.nan_to_num(rho)


def p_from_null(rho, null: np.ndarray) -> np.ndarray:
    """Two sided p value of each observed rho against a chance distribution, as in ``permutation_p``."""
    magnitude = np.sort(np.abs(null))
    observed = np.abs(np.atleast_1d(np.asarray(rho, dtype=float)))
    at_least = len(magnitude) - np.searchsorted(magnitude, observed - 1e-12, side="left")
    return (at_least + 1) / (len(magnitude) + 1)


def simulate_sizes(rates, slope: float, scatter: float, draws: int, rng) -> np.ndarray:
    """Sizes from the model log10(size) = slope * log10(rate) + noise, noise ~ N(0, scatter).

    ``slope`` is how many decades the size changes per decade of cooling rate, and a
    negative slope means slower cooling gives larger crystals. ``scatter`` is the
    spread, in decades, between growths run with the same programme. The constant is
    left out, because ranks do not depend on it.
    """
    log_rate = np.log10(np.asarray(rates, dtype=float))
    return 10 ** (slope * log_rate + rng.normal(0.0, scatter, (draws, len(log_rate))))


def power(rates, slope: float, scatter: float, draws: int = 4000, alpha: float = 0.05,
          seed: int = 0, null: np.ndarray | None = None) -> float:
    """Share of simulated data sets in which the permutation test finds the link at ``alpha``."""
    rng = np.random.default_rng(seed)
    null = null_rhos(rates, seed=seed + 1) if null is None else null
    sizes = simulate_sizes(rates, slope, scatter, draws, rng)
    rx = ranks(rates)
    rx = rx - rx.mean()
    ry = np.argsort(np.argsort(sizes, axis=1), axis=1).astype(float) + 1.0
    ry -= ry.mean(axis=1, keepdims=True)
    denominator = np.sqrt((rx ** 2).sum() * (ry ** 2).sum(axis=1))
    with np.errstate(invalid="ignore", divide="ignore"):
        rho = np.nan_to_num((ry @ rx) / denominator)
    return float(np.mean(p_from_null(rho, null) <= alpha))


def smallest_p_exact(x) -> float:
    """The smallest two sided permutation p value any set of untied sizes could give with rates ``x``.

    Every ordering of the sizes is enumerated, which is possible for up to about 9
    points. The best a data set can do is to put its sizes in exactly the order of
    the rates, and the p value of that arrangement is the share of orderings whose
    |rho| is at least as large. Tied rates make many orderings equally good, which is
    why a sample with tied rates can have a smallest p value above 0.05.
    """
    from itertools import permutations
    m = len(x)
    if m > 9:
        raise ValueError("too many points to enumerate")
    rx = ranks(x)
    rhos = np.array([_rho_from_ranks(rx, np.array(order, dtype=float))
                     for order in permutations(range(1, m + 1))])
    best = np.abs(rhos).max()
    return float(np.mean(np.abs(rhos) >= best - 1e-12))


def permutation_p_exact(x, y) -> float:
    """Two sided permutation p value from every ordering of the sizes (up to about 9 points).

    The same test as ``permutation_p``, without the noise of random shuffles: the share
    of all n! pairings of the observed sizes with the rates whose |rho| is at least the
    observed one. Tied sizes are shuffled as they are, as in ``permutation_p``.
    """
    from itertools import permutations
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if len(x) > 9:
        raise ValueError("too many points to enumerate")
    rx, observed = ranks(x), abs(spearman(x, y))
    hits = total = 0
    for order in permutations(range(len(y))):
        total += 1
        hits += abs(_rho_from_ranks(rx, ranks(y[list(order)]))) >= observed - 1e-12
    return hits / total


def smallest_p_closed(x) -> float:
    """The same floor as ``smallest_p_exact``, from a formula instead of enumeration.

    Let the n rates fall into groups of equal value with sizes t_1, t_2, ... . The
    most extreme data set puts the sizes in the order of the rates, and within a
    group of tied rates the sizes may come in any order without changing rho, which
    gives prod(t_j!) orderings. The mirror image is as extreme for a two sided test,
    which doubles the count. Hence

        p_min = 2 * prod(t_j!) / n!

    for untied sizes and at least two distinct rates. For a one sided test the factor
    2 is dropped.
    """
    from collections import Counter
    from math import factorial, prod
    groups = Counter(float(v) for v in x).values()
    if len(groups) < 2:
        raise ValueError("all rates are equal, which leaves rho undefined")
    return 2 * prod(factorial(t) for t in groups) / factorial(len(x))


def fewest_growths(levels: int, alpha: float = 0.05) -> int:
    """Smallest number of growths per rate, with ``levels`` distinct rates, whose floor is below ``alpha``."""
    from math import factorial
    m = 1
    while 2 * factorial(m) ** levels / factorial(levels * m) >= alpha:
        m += 1
    return m


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the regularised incomplete beta function (Lentz's method)."""
    tiny, qab, qap, qam = 1e-300, a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d; d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c; c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d; d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c; c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-12:
            break
    return h


def t_cdf(t: float, df: int) -> float:
    """Cumulative distribution of Student's t, through the incomplete beta function."""
    from math import exp, lgamma, log
    if t == 0:
        return 0.5
    x = df / (df + t * t)
    a, b = df / 2.0, 0.5
    front = exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * log(x) + b * log(1.0 - x))
    ibeta = front * _betacf(a, b, x) / a if x < (a + 1) / (a + b + 2) else 1.0 - front * _betacf(b, a, 1.0 - x) / b
    return 1.0 - 0.5 * ibeta if t >= 0 else 0.5 * ibeta


def t_quantile(q: float, df: int) -> float:
    """The value of Student's t below which a share ``q`` lies, by bisection on ``t_cdf``."""
    low, high = -1000.0, 1000.0
    for _ in range(200):
        mid = (low + high) / 2
        low, high = (mid, high) if t_cdf(mid, df) < q else (low, mid)
    return (low + high) / 2


@dataclass
class Slope:
    b: float
    interval: tuple[float, float]
    scatter: float
    n: int


def exponent(rates, sizes, level: float = 0.95) -> Slope:
    """Least squares slope of log10(size) on log10(rate), with its Student t interval.

    The slope is the exponent b in size proportional to rate**b, which is the
    physical quantity behind the rank correlation: b = -0.5 for growth limited by
    diffusion, b = -1 for growth at a steady speed of the crystal faces.
    """
    x, y = np.log10(np.asarray(rates, float)), np.log10(np.asarray(sizes, float))
    n = len(x)
    sxx = ((x - x.mean()) ** 2).sum()
    b = float(((x - x.mean()) * (y - y.mean())).sum() / sxx)
    a = y.mean() - b * x.mean()
    s = float(np.sqrt(((y - a - b * x) ** 2).sum() / (n - 2)))
    half = t_quantile(0.5 + level / 2, n - 2) * s / np.sqrt(sxx)
    return Slope(b, (b - half, b + half), s, n)


def rho_bounds(rates, intervals) -> tuple[float, float, float]:
    """Smallest and largest rho, and smallest p, when each size may lie anywhere in its interval.

    ``intervals`` holds (low, high) for each size, with high = inf for "over" and low =
    0 for "up to". Every strict ordering of the sizes is tried, and an ordering counts
    if values inside the intervals can realise it, which is checked by giving each size
    in turn the smallest value its interval and the previous size allow.
    """
    from itertools import permutations
    m = len(rates)
    rx = ranks(rates)
    all_orders = list(permutations(range(m)))
    null = np.array([_rho_from_ranks(rx, np.argsort(order).astype(float) + 1) for order in all_orders])
    best_low, best_high, best_p = np.inf, -np.inf, 1.0
    for order, rho in zip(all_orders, null):  # order lists the size indices from smallest to largest
        value, feasible = -np.inf, True
        for i in order:
            low, high = intervals[i]
            value = max(value + 1e-9, low)
            if value > high:
                feasible = False
                break
        if not feasible:
            continue
        best_low, best_high = min(best_low, rho), max(best_high, rho)
        best_p = min(best_p, float(np.mean(np.abs(null) >= abs(rho) - 1e-12)))
    return float(best_low), float(best_high), best_p


def design(n: int, low: float, high: float, levels: int) -> list[float]:
    """``n`` growths spread over ``levels`` cooling rates, evenly spaced in log from ``low`` to ``high``.

    The growths are shared out as evenly as possible, the lowest rates first.
    """
    values = np.geomspace(low, high, levels) if levels > 1 else np.array([low])
    return [float(values[i % levels]) for i in range(n)]


def furnace_days(rates, span_c: float) -> float:
    """Furnace time, in days, of the slow cooling steps alone: span / rate summed over the growths."""
    return float(sum(span_c / r for r in rates) / 24.0)


# --------------------------------------------------------------------------- record structure


def chapman(n1: int, n2: int, m: int) -> float:
    """Chapman's capture and recapture estimate of a total, from two lists of sizes n1 and n2 sharing m.

    It assumes every item is equally likely to be on each list, independently. Items that
    are easy to find by both routes make it an underestimate.
    """
    return (n1 + 1) * (n2 + 1) / (m + 1) - 1


def inverse_simpson(counts) -> float:
    """Effective number of equally common categories, 1 / sum(p^2) (Hill's number of order 2).

    Ten links spread evenly over ten sources give 10. Ten links all to one source give 1.
    """
    total = float(sum(counts))
    return 1.0 / sum((c / total) ** 2 for c in counts if c)


def exponent_from_nucleation(a: float) -> float:
    """Exponent b in size ~ rate**b when the amount crystallised is fixed and N ~ rate**a crystals share it.

    The lever rule fixes the volume V that crystallises between the start and the end of
    the slow cool, whatever the rate. If N crystals of similar shape share it, each has a
    volume V/N, which means a linear size L ~ (V/N)**(1/3) ~ rate**(-a/3).
    """
    return -a / 3.0


def read_table(path: Path) -> list[dict]:
    with Path(path).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))
