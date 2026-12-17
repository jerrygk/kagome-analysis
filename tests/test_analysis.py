"""The statistics of stage 4, checked on data where the right answer is known."""
import numpy as np
import pytest

from kgr import analysis


def test_ranks_average_ties():
    assert list(analysis.ranks([10, 20, 20, 30])) == [1, 2.5, 2.5, 4]


def test_spearman_is_one_for_any_increasing_relation():
    x = np.arange(1, 20)
    assert analysis.spearman(x, np.exp(x)) == pytest.approx(1)
    assert analysis.spearman(x, -x ** 3) == pytest.approx(-1)


def test_spearman_matches_the_textbook_formula_without_ties():
    rng = np.random.default_rng(1)
    x, y = rng.normal(size=25), rng.normal(size=25)
    d = analysis.ranks(x) - analysis.ranks(y)
    n = len(x)
    assert analysis.spearman(x, y) == pytest.approx(1 - 6 * (d ** 2).sum() / (n * (n ** 2 - 1)))


def test_permutation_test_holds_its_false_positive_rate():
    # With no link between x and y, p < 0.05 should happen about 5 % of the time.
    rng = np.random.default_rng(2)
    rejections = sum(
        analysis.permutation_p(rng.normal(size=20), rng.normal(size=20), n=400, seed=k) < 0.05
        for k in range(200)
    )
    assert 2 <= rejections <= 20  # 5 % of 200 is 10; binomial spread allows 2 to 20


def test_permutation_test_finds_a_real_link():
    # Simulated recipes: log size falls with log rate, plus scatter as large as the effect.
    rng = np.random.default_rng(3)
    log_rate = rng.uniform(0, 2, size=30)
    log_size = -0.5 * log_rate + rng.normal(scale=0.3, size=30)
    result = analysis.test_association(10 ** log_rate, 10 ** log_size, n=2000)
    assert result.rho < -0.4
    assert result.p < 0.01
    assert result.interval[0] < result.rho < result.interval[1] < 0


def test_bootstrap_interval_covers_zero_when_there_is_nothing():
    rng = np.random.default_rng(4)
    low, high = analysis.bootstrap_interval(rng.normal(size=40), rng.normal(size=40), n=2000)
    assert low < 0 < high


def row(key, size, paper, **extra):
    base = {"recipe_key": key, "largest_size_mm": size, "arxiv_id": paper, "size_bound": "", "size_basis": "",
            "size_refers_to": "as_grown_crystal", "size_as_written": ""}
    base.update(extra)
    return base


def test_distinct_recipes_count_a_reused_recipe_once_and_keep_its_largest_size():
    rows = [row("a", "1", "p1"), row("a", "3", "p2"), row("b", "", "p3")]
    groups = {g["recipe_key"]: g for g in analysis.distinct_recipes(rows)}
    assert len(groups) == 2
    assert groups["a"]["n_papers"] == 2 and groups["a"]["largest_size_mm"] == "3"
    assert groups["a"]["papers"] == ["p1", "p2"]


def test_primary_sample_follows_the_plan():
    good = dict(recipe_origin="original", family="AV3Sb5", method="self_flux", size_refers_to="as_grown_crystal",
                largest_size_mm="2", slowest_rate_c_per_h="2", checks_failed="")
    assert analysis.primary_sample([good]) == [good]
    for change in (dict(recipe_origin="cited"), dict(family="CsCr3Sb5"), dict(method="foreign_flux"),
                   dict(size_refers_to="measured_sample"), dict(slowest_rate_c_per_h=""),
                   dict(checks_failed="size_implausible")):
        assert analysis.primary_sample([dict(good, **change)]) == []


def test_filter_before_collapse_keeps_the_as_grown_size():
    # A larger measured-sample size must not replace an as-grown size of the same recipe.
    base = dict(recipe_origin="original", family="AV3Sb5", method="self_flux", slowest_rate_c_per_h="2",
                checks_failed="", recipe_key="k", size_bound="", size_basis="", size_as_written="")
    rows = [dict(base, arxiv_id="p1", largest_size_mm="2", size_refers_to="as_grown_crystal"),
            dict(base, arxiv_id="p2", largest_size_mm="9", size_refers_to="measured_sample", checks_failed="unparsed_ratio")]
    groups = analysis.distinct_recipes(analysis.primary_sample(rows))
    assert len(groups) == 1 and groups[0]["largest_size_mm"] == "2" and groups[0]["size_from"] == "p1"
    merged = analysis.distinct_recipes(rows)[0]
    assert merged["checks_failed"] == "unparsed_ratio" and merged["size_from"] == "p2"


def test_gives_programme():
    assert analysis.gives_programme({"max_temperature_c": "1000"})
    assert not analysis.gives_programme({"max_temperature_c": "", "slowest_rate_c_per_h": ""})


# --------------------------------------------------------------------------- design


def test_shared_null_gives_the_same_p_as_shuffling_each_data_set():
    # The one-off chance distribution must reproduce permutation_p on any data set
    # whose sizes have no ties, including rates with ties.
    rng = np.random.default_rng(5)
    rates = [1, 2, 2, 2, 2, 3.1]
    null = analysis.null_rhos(rates, n=40_000, seed=1)
    for k in range(5):
        sizes = rng.lognormal(size=6)
        direct = analysis.permutation_p(rates, sizes, n=40_000, seed=k)
        shared = analysis.p_from_null(analysis.spearman(rates, sizes), null)[0]
        assert abs(direct - shared) < 0.02


def test_power_is_alpha_when_there_is_no_link():
    rates = analysis.design(16, 0.5, 5, 4)
    assert abs(analysis.power(rates, slope=0.0, scatter=0.2, draws=6000, seed=3) - 0.05) < 0.015


def test_power_grows_with_the_number_of_growths_and_the_effect():
    small = analysis.power(analysis.design(6, 0.5, 5, 3), slope=-0.5, scatter=0.2, draws=3000)
    large = analysis.power(analysis.design(24, 0.5, 5, 4), slope=-0.5, scatter=0.2, draws=3000)
    stronger = analysis.power(analysis.design(6, 0.5, 5, 3), slope=-1.0, scatter=0.2, draws=3000)
    assert small < large and small < stronger
    assert large > 0.9


def test_clustered_rates_have_almost_no_power():
    # The literature's six rates, with the effect and scatter used in notebook 04.
    p = analysis.power([1, 2, 2, 2, 2, 3.1], slope=-0.5, scatter=0.35, draws=6000, seed=1)
    assert p < 0.05


def test_design_and_furnace_days():
    assert analysis.design(5, 1, 4, 3) == [1.0, 2.0, 4.0, 1.0, 2.0]
    assert analysis.furnace_days([1, 2], span_c=300) == pytest.approx((300 + 150) / 24)


def test_smallest_p_exact():
    # Six untied rates: the best ordering is 2 of 720 arrangements.
    assert analysis.smallest_p_exact([1, 2, 3, 4, 5, 6]) == pytest.approx(2 / 720)
    # Four of six tied: the middle four can be in any order, 2 x 4! = 48 of 720.
    assert analysis.smallest_p_exact([1, 2, 2, 2, 2, 3.1]) == pytest.approx(48 / 720)
    # Four points can never reach 0.05: the best is 2 of 24.
    assert analysis.smallest_p_exact([1, 2, 3, 4]) == pytest.approx(2 / 24)


def test_closed_form_floor_matches_enumeration():
    for x in ([1, 2, 2, 2, 2, 3.1], [1, 2, 3, 4], [1, 1, 2, 2, 3, 3], [1, 2, 2, 2, 2, 2, 3.1], [1, 1, 2, 2, 3, 3, 4]):
        assert analysis.smallest_p_closed(x) == pytest.approx(analysis.smallest_p_exact(x))
    with pytest.raises(ValueError):
        analysis.smallest_p_closed([2, 2, 2])


def test_fewest_growths_per_rate():
    assert analysis.fewest_growths(2) == 4   # 2 x 4! x 4! / 8! = 0.029
    assert analysis.fewest_growths(3) == 2   # 2 x 2!^3 / 6! = 0.022
    assert analysis.fewest_growths(4) == 2


def test_t_quantiles_match_tables():
    for df, expected in ((1, 12.706), (4, 2.776), (10, 2.228), (30, 2.042)):
        assert analysis.t_quantile(0.975, df) == pytest.approx(expected, abs=1e-3)


def test_exponent_matches_least_squares_and_its_interval_covers():
    rng = np.random.default_rng(7)
    rates = 10 ** rng.uniform(-0.5, 1, 40)
    sizes = 10 ** (0.3 - 0.5 * np.log10(rates) + rng.normal(0, 0.1, 40))
    assert analysis.exponent(rates, sizes).b == pytest.approx(np.polyfit(np.log10(rates), np.log10(sizes), 1)[0])
    # Over many small data sets the 95 % interval should contain the true slope about 95 % of the time.
    hits = 0
    for k in range(400):
        r = 10 ** rng.uniform(-0.3, 0.7, 8)
        s = 10 ** (-0.5 * np.log10(r) + rng.normal(0, 0.2, 8))
        lo, hi = analysis.exponent(r, s).interval
        hits += lo <= -0.5 <= hi
    assert 0.91 <= hits / 400 <= 0.985


def test_rho_bounds():
    # Exact sizes give a single rho, and its p equals the permutation p of that data set.
    low, high, p = analysis.rho_bounds([1, 2, 3, 4], [(4, 4), (3, 3), (2, 2), (1, 1)])
    assert low == pytest.approx(-1) and high == pytest.approx(-1) and p == pytest.approx(2 / 24)
    # Wide intervals allow every ordering.
    low, high, _ = analysis.rho_bounds([1, 2, 3], [(0, 10)] * 3)
    assert low == pytest.approx(-1) and high == pytest.approx(1)


def test_exact_permutation_p_is_the_limit_of_the_shuffled_one():
    x, y = [1, 2, 2, 2, 2, 3.1], [2, 20, 4, 6, 2, 0.25]
    exact = analysis.permutation_p_exact(x, y)
    assert exact == pytest.approx(576 / 720)
    assert abs(analysis.permutation_p(x, y, n=20_000, seed=1) - exact) < 0.01


def test_record_structure_helpers():
    assert analysis.chapman(593, 622, 538) == pytest.approx(685.6, abs=0.1)
    assert analysis.inverse_simpson([5, 5]) == pytest.approx(2)
    assert analysis.inverse_simpson([10]) == pytest.approx(1)
    assert analysis.exponent_from_nucleation(1.0) == pytest.approx(-1 / 3)
