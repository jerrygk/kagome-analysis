"""The R script in r/ against the Python analysis: two implementations, one answer.

The script needs only base R (`Rscript`). Without it the tests are skipped, and the
reason is printed.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from kgr import analysis

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "r" / "stage4.R"
TABLE = ROOT / "data" / "growth_records.csv"
RSCRIPT = shutil.which("Rscript")
pytestmark = pytest.mark.skipif(RSCRIPT is None, reason="R is not installed (see r/README.md)")

# The ranges of notebook 05, section 9, written there and in r/stage4.R.
RANGES = {"2012.09097": (1, 3), "2103.09188": (2, float("inf")), "2107.02688": (0, 4),
          "2211.04570": (2, 10), "2308.04128": (2, 2), "2411.05611": (0.25, 0.25)}


@pytest.fixture(scope="module")
def r_values():
    out = subprocess.run([RSCRIPT, str(SCRIPT), str(TABLE), "--json"], capture_output=True, text=True,
                         check=True, cwd=ROOT)
    return json.loads(out.stdout)


@pytest.fixture(scope="module")
def primary():
    rows = analysis.read_table(TABLE)
    own = [r for r in rows if analysis.gives_programme(r)]
    return analysis.distinct_recipes(analysis.primary_sample(own))


def test_deterministic_numbers_agree(r_values, primary):
    x = [float(r["slowest_rate_c_per_h"]) for r in primary]
    y = [float(r["largest_size_mm"]) for r in primary]
    fit = analysis.exponent(x, y)
    low, high, p_best = analysis.rho_bounds(x, [RANGES[r["papers"][0]] for r in primary])
    python = {"n_primary": len(x), "rho": analysis.spearman(x, y), "p_exact": analysis.permutation_p_exact(x, y),
              "p_floor": analysis.smallest_p_closed(x), "b": fit.b, "b_lo": fit.interval[0],
              "b_hi": fit.interval[1], "rho_low": low, "rho_high": high, "p_best": p_best}
    for key, value in python.items():
        assert r_values[key] == pytest.approx(value, abs=1e-6), key


def test_bootstrap_agrees_within_its_noise(r_values, primary):
    # R and NumPy draw different random numbers. With six points rho takes few values,
    # so the interval's ends jump between neighbouring values: over Python seeds 0 to 19
    # the lower end stays at -0.949 and the upper end moves between 0.866 and 0.894.
    # A tolerance of 0.05 covers that jump and nothing larger.
    x = [float(r["slowest_rate_c_per_h"]) for r in primary]
    y = [float(r["largest_size_mm"]) for r in primary]
    low, high = analysis.bootstrap_interval(x, y, n=10_000, seed=0)
    assert r_values["boot_lo"] == pytest.approx(low, abs=0.05)
    assert r_values["boot_hi"] == pytest.approx(high, abs=0.05)


def test_ranges_match_notebook_05():
    # The ranges are typed in three places; this keeps the test's copy equal to the notebook's.
    notebook = json.loads((ROOT / "notebooks" / "05_experiment_design.ipynb").read_text(encoding="utf-8"))
    source = "".join("".join(cell["source"]) for cell in notebook["cells"] if cell["cell_type"] == "code")
    script = SCRIPT.read_text(encoding="utf-8")
    for paper, (low, high) in RANGES.items():
        python_high = 'float("inf")' if high == float("inf") else f"{high:g}"
        r_high = "Inf" if high == float("inf") else f"{high:g}"
        assert f'"{paper}": ({low:g}, {python_high})' in source, paper
        assert f'"{paper}" = c({low:g}, {r_high})' in script, paper
