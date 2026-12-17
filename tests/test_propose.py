"""The Gaussian-process proposer (kgr.propose): PyTorch against NumPy, and against known answers.

PyTorch is an optional extra (`pip install -e ".[ml]"`); without it these tests are skipped.
"""
import math

import numpy as np
import pytest

torch = pytest.importorskip("torch")
from kgr import propose  # noqa: E402

propose.limit_threads()


def noisy_curve(seed=0, n=8, noise=0.05):
    rng = np.random.default_rng(seed)
    x = np.sort(rng.random(n))
    return x, np.sin(4 * x) + rng.normal(0, noise, n)


def test_torch_posterior_equals_numpy_closed_form():
    x, y = noisy_curve()
    gp = propose.GP(x, y)
    xs = np.linspace(0, 1, 50)
    mean_t, sd_t = gp.posterior(xs)
    mean_n, sd_n = propose.posterior_numpy(x, y, xs, gp.settings)
    assert mean_t == pytest.approx(mean_n, abs=1e-9)
    assert sd_t == pytest.approx(sd_n, abs=1e-9)


def test_fit_follows_a_smooth_curve():
    x, y = noisy_curve(n=12, noise=0.02)
    gp = propose.GP(x, y)
    xs = np.linspace(0.1, 0.9, 9)
    mean, sd = gp.posterior(xs)
    assert np.abs(mean - np.sin(4 * xs)).max() < 0.1
    assert (sd < 0.2).all()


def test_marginal_likelihood_prefers_the_fitted_settings():
    x, y = noisy_curve()
    gp = propose.GP(x, y)
    fitted = torch.log(torch.tensor([gp.settings.lengthscale, gp.settings.signal, gp.settings.noise],
                                    dtype=propose.DTYPE))
    worse = fitted + torch.tensor([1.0, 0.0, 0.0], dtype=propose.DTYPE)  # lengthscale times e
    assert gp.neg_log_marginal(fitted) < gp.neg_log_marginal(worse)


def test_expected_improvement_closed_form():
    mean, sd, best = np.array([0.0, 0.5, -1.0]), np.array([1.0, 0.2, 2.0]), 0.3
    ei = propose.expected_improvement(mean, sd, best)
    for m, s, e in zip(mean, sd, ei):
        z = (m - best) / s
        cdf = 0.5 * (1 + math.erf(z / math.sqrt(2)))
        pdf = math.exp(-z * z / 2) / math.sqrt(2 * math.pi)
        assert e == pytest.approx((m - best) * cdf + s * pdf, abs=1e-12)
    assert (ei >= 0).all()
    # At equal mean, more uncertainty means more to gain.
    assert propose.expected_improvement([0.0, 0.0], [0.1, 1.0], 0.3)[1] > \
        propose.expected_improvement([0.0, 0.0], [0.1, 1.0], 0.3)[0]


@pytest.mark.parametrize("best", [0.7, 1.5, 3.5])
def test_furnace_best_rate_is_the_maximum(best):
    furnace = propose.Furnace(best=best)
    rates = np.geomspace(propose.LOW_RATE, propose.HIGH_RATE, 100_001)
    assert rates[np.argmax(furnace.expected(rates))] == pytest.approx(best, rel=1e-3)
    assert furnace.best_rate() == pytest.approx(best, rel=1e-12)
    assert furnace.regret(best) == pytest.approx(0.0, abs=1e-12)


def test_proposal_stays_in_range():
    furnace = propose.Furnace()
    rng = np.random.default_rng(1)
    rates = [0.5, 1.58, 5.0]
    nxt, _ = propose.propose(rates, furnace.grow(rates, rng))
    assert propose.LOW_RATE <= nxt <= propose.HIGH_RATE


@pytest.mark.parametrize("best", [0.8, 3.0])
def test_finds_the_best_rate_without_noise(best):
    # The optimum is placed away from the starting rates (0.5, 1.58 and 5 °C/h), so the
    # proposer has to move to it rather than recommend a rate it already tried.
    torch.manual_seed(0)
    furnace = propose.Furnace(scatter=0.0, best=best)
    rng = np.random.default_rng(0)
    regrets = propose.campaign_bo(furnace, budget=10, rng=rng)
    assert regrets[-1] < 0.002  # decades: within about 0.5 % of the best value
