"""A demonstration: proposing the next growth with a Gaussian process.

Why this module exists: a crystal grower with one furnace has to choose the next
programme from the few growths already run. Bayesian optimisation makes that choice
explicit. A Gaussian process (GP) is fitted to the outcomes so far, which gives, for
every candidate cooling rate, a predicted outcome and an uncertainty, and the next
growth goes where the *expected improvement* over the best result so far is largest.
Expected improvement is large both where the prediction is good and where it is
uncertain, so the method balances using what is known against learning more.

The method needs outcomes measured on one scale in one furnace. The literature table
mixes laboratories, furnaces and ways of reporting size, so the method is not run on
it. It is tested instead on a simulated furnace whose answer is known (notebook 07),
where it is compared with the fixed grid of notebook 05.

The GP and expected improvement are written out in PyTorch, so that every step can be
read. PyTorch supplies the gradients for fitting the kernel's three settings by
maximising the log marginal likelihood. ``posterior_numpy`` repeats the posterior in
NumPy, and the tests require the two to agree. Everything runs in float64 on the CPU.

    python -m kgr.propose      compare the proposer with the grid on simulated campaigns
"""
from __future__ import annotations

import argparse
import math
from dataclasses import dataclass

import numpy as np
import torch

from . import analysis

DTYPE = torch.float64
LOW_RATE, HIGH_RATE = 0.5, 5.0  # °C/h, the range of notebook 05 (its assumption A2)


def limit_threads(n: int = 8) -> None:
    """Keep PyTorch to ``n`` CPU threads, so that a run leaves room for other work."""
    torch.set_num_threads(n)


# --------------------------------------------------------------------------- the Gaussian process


def kernel(a: torch.Tensor, b: torch.Tensor, lengthscale, signal) -> torch.Tensor:
    """Squared-exponential covariance: signal^2 * exp(-(a - b)^2 / (2 lengthscale^2)).

    Two inputs close together (compared with the lengthscale) get outcomes that move
    together; inputs far apart are nearly independent. ``signal`` sets how far the
    outcome typically strays from its mean.
    """
    d = a.reshape(-1, 1) - b.reshape(1, -1)
    return signal ** 2 * torch.exp(-0.5 * (d / lengthscale) ** 2)


@dataclass
class Settings:
    """The kernel's three settings, on the standardised scale of the outcome."""
    lengthscale: float
    signal: float
    noise: float


class GP:
    """A Gaussian process on one input in [0, 1] with Gaussian noise.

    The outcome is standardised (mean 0, standard deviation 1) before fitting, and
    predictions are returned on the original scale.
    """

    def __init__(self, x, y, steps: int = 150, lr: float = 0.05):
        self.x = torch.as_tensor(np.asarray(x, float), dtype=DTYPE)
        y = torch.as_tensor(np.asarray(y, float), dtype=DTYPE)
        self.y_mean = y.mean()
        self.y_sd = y.std() if len(y) > 1 and y.std() > 0 else torch.tensor(1.0, dtype=DTYPE)
        self.z = (y - self.y_mean) / self.y_sd
        self.settings = self.fit(steps, lr)

    # The settings are kept as logarithms, so that gradient steps can never make them
    # negative, and clamped to a sensible range: a lengthscale below 0.05 of the input
    # range would let the curve thread through every noisy point.
    @staticmethod
    def _unpack(raw: torch.Tensor):
        lengthscale = torch.exp(raw[0]).clamp(0.05, 5.0)
        signal = torch.exp(raw[1]).clamp(0.05, 10.0)
        noise = torch.exp(raw[2]).clamp(1e-3, 2.0)
        return lengthscale, signal, noise

    def neg_log_marginal(self, raw: torch.Tensor) -> torch.Tensor:
        """Minus the log probability of the observed outcomes given the settings.

        With K the kernel matrix plus noise^2 on its diagonal and L its Cholesky
        factor (K = L L^T), the log marginal likelihood of z is
            -1/2 z^T K^-1 z - sum(log diag L) - n/2 log(2 pi).
        The first term rewards fitting the data, the second penalises a flexible
        (large-determinant) model, so maximising it chooses the settings without
        a separate validation set.
        """
        lengthscale, signal, noise = self._unpack(raw)
        n = len(self.z)
        K = kernel(self.x, self.x, lengthscale, signal) + (noise ** 2 + 1e-9) * torch.eye(n, dtype=DTYPE)
        L = torch.linalg.cholesky(K)
        alpha = torch.cholesky_solve(self.z.reshape(-1, 1), L)
        return 0.5 * (self.z.reshape(1, -1) @ alpha).squeeze() + torch.log(torch.diagonal(L)).sum() \
            + 0.5 * n * math.log(2 * math.pi)

    def fit(self, steps: int, lr: float) -> Settings:
        raw = torch.tensor([math.log(0.3), 0.0, math.log(0.3)], dtype=DTYPE, requires_grad=True)
        optimiser = torch.optim.Adam([raw], lr=lr)
        for _ in range(steps):
            optimiser.zero_grad()
            loss = self.neg_log_marginal(raw)
            loss.backward()  # PyTorch's automatic differentiation gives the gradient
            optimiser.step()
        lengthscale, signal, noise = (float(v) for v in self._unpack(raw.detach()))
        return Settings(lengthscale, signal, noise)

    def posterior(self, xs) -> tuple[np.ndarray, np.ndarray]:
        """Mean and standard deviation of the underlying curve (without noise) at ``xs``."""
        s = self.settings
        xs = torch.as_tensor(np.asarray(xs, float), dtype=DTYPE)
        n = len(self.z)
        K = kernel(self.x, self.x, s.lengthscale, s.signal) + (s.noise ** 2 + 1e-9) * torch.eye(n, dtype=DTYPE)
        L = torch.linalg.cholesky(K)
        Ks = kernel(xs, self.x, s.lengthscale, s.signal)
        mean = Ks @ torch.cholesky_solve(self.z.reshape(-1, 1), L)
        v = torch.linalg.solve_triangular(L, Ks.T, upper=False)
        var = (s.signal ** 2 - (v ** 2).sum(0)).clamp_min(1e-12)
        return ((mean.squeeze(1) * self.y_sd + self.y_mean).numpy(),
                (var.sqrt() * self.y_sd).numpy())


def posterior_numpy(x, y, xs, settings: Settings) -> tuple[np.ndarray, np.ndarray]:
    """The same posterior as ``GP.posterior`` for given settings, in NumPy with plain inverses."""
    x, y, xs = (np.asarray(v, float) for v in (x, y, xs))
    y_mean = y.mean()
    y_sd = y.std(ddof=1) if len(y) > 1 and y.std(ddof=1) > 0 else 1.0
    z = (y - y_mean) / y_sd
    k = lambda a, b: settings.signal ** 2 * np.exp(-0.5 * ((a[:, None] - b[None, :]) / settings.lengthscale) ** 2)
    K = k(x, x) + (settings.noise ** 2 + 1e-9) * np.eye(len(x))
    Ks = k(xs, x)
    K_inv = np.linalg.inv(K)
    mean = Ks @ K_inv @ z
    var = np.clip(settings.signal ** 2 - np.einsum("ij,jk,ik->i", Ks, K_inv, Ks), 1e-12, None)
    return mean * y_sd + y_mean, np.sqrt(var) * y_sd


# --------------------------------------------------------------------------- expected improvement


def expected_improvement(mean, sd, best: float) -> np.ndarray:
    """E[max(f - best, 0)] when f is normal with this mean and standard deviation.

    With z = (mean - best) / sd the closed form is
        EI = (mean - best) * Phi(z) + sd * phi(z),
    where Phi and phi are the standard normal distribution and density. The first
    term is the gain expected from a good prediction, the second the gain expected
    from uncertainty alone.
    """
    mean = torch.as_tensor(np.asarray(mean, float), dtype=DTYPE)
    sd = torch.as_tensor(np.asarray(sd, float), dtype=DTYPE)
    z = (mean - best) / sd
    normal = torch.distributions.Normal(torch.tensor(0.0, dtype=DTYPE), torch.tensor(1.0, dtype=DTYPE))
    return ((mean - best) * normal.cdf(z) + sd * torch.exp(normal.log_prob(z))).numpy()


def to_unit(rate) -> np.ndarray:
    """Cooling rate to the GP's input: log10(rate) mapped from [LOW_RATE, HIGH_RATE] onto [0, 1]."""
    lo, hi = math.log10(LOW_RATE), math.log10(HIGH_RATE)
    return (np.log10(np.asarray(rate, float)) - lo) / (hi - lo)


CANDIDATES = np.geomspace(LOW_RATE, HIGH_RATE, 201)


def propose(rates, values) -> tuple[float, GP]:
    """The next cooling rate to try, and the GP it came from.

    The best result so far is taken as the highest *predicted* value at the rates
    already tried, not the highest observed one, because with noisy outcomes the
    highest observation is often a lucky draw.
    """
    gp = GP(to_unit(rates), values)
    mean, sd = gp.posterior(to_unit(CANDIDATES))
    best = float(gp.posterior(to_unit(rates))[0].max())
    return float(CANDIDATES[int(np.argmax(expected_improvement(mean, sd, best)))]), gp


def recommend(gp: GP) -> float:
    """The rate the fitted GP predicts to be best, which is what the grower would run next for keeps."""
    mean, _ = gp.posterior(to_unit(CANDIDATES))
    return float(CANDIDATES[int(np.argmax(mean))])


# --------------------------------------------------------------------------- the simulated furnace


@dataclass
class Furnace:
    """A simulated furnace whose answer is known.

    The value of a growth is the logarithm of its crystal size minus the cost of the
    furnace time its slow cooling takes:
        value = slope * log10(rate) + noise - cost * span / (24 * rate).
    Slower cooling gives larger crystals (slope < 0, as in notebook 05) but occupies
    the furnace for longer, so the best rate lies inside the range. The cost of a
    furnace day, in decades of crystal size, is an assumption; it is set from the
    best rate wanted, ``best``, through cost = -slope * 24 * best / (span * ln 10).
    """
    slope: float = -0.5
    scatter: float = 0.1
    span: float = 300.0
    best: float = 1.5

    @property
    def cost(self) -> float:
        return -self.slope * 24 * self.best / (self.span * math.log(10))

    def expected(self, rate) -> np.ndarray:
        rate = np.asarray(rate, float)
        return self.slope * np.log10(rate) - self.cost * self.span / (24 * rate)

    def grow(self, rate, rng) -> np.ndarray:
        rate = np.asarray(rate, float)
        return self.expected(rate) + rng.normal(0.0, self.scatter, rate.shape)

    def best_rate(self) -> float:
        """Where d(value)/d(rate) = 0: slope / (rate ln 10) + cost span / (24 rate^2) = 0."""
        return -self.cost * self.span * math.log(10) / (24 * self.slope)

    def regret(self, rate: float) -> float:
        """How much worse, in decades of value, a chosen rate is than the best one."""
        return float(self.expected(self.best_rate()) - self.expected(rate))


def campaign_bo(furnace: Furnace, budget: int, rng, start=(0.5, 1.58, 5.0), chosen: list | None = None) -> list[float]:
    """Regret of the recommended rate after each growth, from growth len(start) to ``budget``.

    If ``chosen`` is a list, the rate recommended at the end is appended to it.
    """
    rates = list(start)
    values = list(furnace.grow(rates, rng))
    regrets = []
    while True:
        nxt, gp = propose(rates, values)
        best = recommend(gp)
        regrets.append(furnace.regret(best))
        if len(rates) == budget:
            if chosen is not None:
                chosen.append(best)
            return regrets
        rates.append(nxt)
        values.append(float(furnace.grow(nxt, rng)))


def campaign_grid(furnace: Furnace, budget: int, rng, levels: int = 4, first: int = 3,
                  chosen: list | None = None) -> list[float]:
    """The same for the fixed grid of notebook 05: rates cycled over ``levels`` values, the
    recommendation being the tried rate with the best mean observed value."""
    plan = analysis.design(budget, LOW_RATE, HIGH_RATE, levels)
    values = furnace.grow(plan, rng)
    regrets = []
    for k in range(first, budget + 1):
        tried = {}
        for rate, value in zip(plan[:k], values[:k]):
            tried.setdefault(rate, []).append(value)
        best = max(tried, key=lambda r: np.mean(tried[r]))
        regrets.append(furnace.regret(best))
    if chosen is not None:
        chosen.append(best)
    return regrets


OPTIMUM_RANGE = (0.7, 3.5)  # °C/h: where the simulated best rate is drawn, log-uniformly


def compare(campaigns: int = 50, budget: int = 12, scatter: float = 0.1, seed: int = 0,
            bad: float = 0.05) -> dict:
    """Regret after each growth, for the proposer and the grid, over simulated campaigns.

    Each campaign gets its own furnace, whose best rate is drawn log-uniformly from
    OPTIMUM_RANGE, so that neither strategy profits from a starting rate or a grid
    rate that happens to lie on the optimum. Both strategies meet the same furnaces.
    The mean, its standard error, the median and the share of campaigns whose regret
    exceeds ``bad`` decades are returned for each strategy, because the mean alone
    hides whether a strategy is usually good and sometimes poor, or always middling.
    """
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)
    low, high = np.log(OPTIMUM_RANGE[0]), np.log(OPTIMUM_RANGE[1])
    furnaces = [Furnace(scatter=scatter, best=float(np.exp(rng.uniform(low, high)))) for _ in range(campaigns)]
    chosen = {"bo": [], "grid": []}
    runs = {"bo": np.array([campaign_bo(f, budget, rng, chosen=chosen["bo"]) for f in furnaces]),
            "grid": np.array([campaign_grid(f, budget, rng, chosen=chosen["grid"]) for f in furnaces])}
    result = {"growths": list(range(3, budget + 1)), "optima": np.array([f.best for f in furnaces])}
    for name, regrets in runs.items():
        final = np.array(chosen[name])
        poor = regrets[:, -1] > bad
        at_edge = np.isclose(final, LOW_RATE) | np.isclose(final, HIGH_RATE)
        result[name] = regrets.mean(0)
        result[f"{name}_se"] = regrets.std(0, ddof=1) / np.sqrt(campaigns)
        result[f"{name}_median"] = np.median(regrets, 0)
        result[f"{name}_bad"] = (regrets > bad).mean(0)
        result[f"{name}_final_rates"] = final
        result[f"{name}_poor_at_edge"] = float(at_edge[poor].mean()) if poor.any() else float("nan")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare the proposer with the fixed grid on a simulated furnace.")
    parser.add_argument("--campaigns", type=int, default=50)
    parser.add_argument("--budget", type=int, default=12)
    parser.add_argument("--scatter", type=float, default=0.1)
    arguments = parser.parse_args()
    limit_threads()
    result = compare(arguments.campaigns, arguments.budget, arguments.scatter)
    print(f"best rate drawn from {OPTIMUM_RANGE[0]} to {OPTIMUM_RANGE[1]} °C/h; regret in decades over "
          f"{arguments.campaigns} campaigns (mean / median / share above 0.05)")
    for i, k in enumerate(result["growths"]):
        print(f"after {k:2d} growths   proposer {result['bo'][i]:.3f} / {result['bo_median'][i]:.3f} / "
              f"{result['bo_bad'][i]:.2f}   grid {result['grid'][i]:.3f} / {result['grid_median'][i]:.3f} / "
              f"{result['grid_bad'][i]:.2f}")


if __name__ == "__main__":
    main()
