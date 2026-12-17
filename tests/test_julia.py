"""The Julia power simulation in julia/ against the Python analysis.

The script needs only Julia's standard library (`julia` on the path). Without it the
tests are skipped, and the reason is printed.
"""
import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from kgr import analysis

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "julia" / "power.jl"
JULIA = shutil.which("julia")
DRAWS = 8000
pytestmark = pytest.mark.skipif(JULIA is None, reason="Julia is not installed (see julia/README.md)")


@pytest.fixture(scope="module")
def julia_values():
    out = subprocess.run([JULIA, "--startup-file=no", str(SCRIPT), "--json", "--draws", str(DRAWS)],
                         capture_output=True, text=True, check=True, cwd=ROOT, timeout=600)
    return json.loads(out.stdout)


RATES = analysis.design(16, 0.5, 5, 4)


def test_design_numbers_agree(julia_values):
    assert [julia_values[f"rate_{i}"] for i in range(1, 5)] == pytest.approx(sorted(set(RATES)), rel=1e-9)
    assert julia_values["furnace_days"] == pytest.approx(analysis.furnace_days(RATES, 300), rel=1e-9)
    assert julia_values["design_floor"] == pytest.approx(analysis.smallest_p_closed(RATES), rel=1e-9)


def within_noise(julia_power, python_power, draws):
    # Two independent simulations of `draws` series each. Their difference has a
    # binomial standard error of sqrt(p (1 - p) (2 / draws)); four of those, plus 0.01
    # for the noise of the two chance distributions (20 000 shuffles each), is the
    # tolerance. A real disagreement in the method would exceed it.
    p = (julia_power + python_power) / 2
    tolerance = 4 * math.sqrt(max(p * (1 - p), 0.0025) * 2 / draws) + 0.01
    return abs(julia_power - python_power) <= tolerance, tolerance


@pytest.mark.parametrize("scatter", [0.2, 0.35, 0.42])
def test_diffusion_power_agrees(julia_values, scatter):
    python = analysis.power(RATES, -0.5, scatter, draws=DRAWS, seed=5)
    ok, tolerance = within_noise(julia_values[f"power_b-0.5_s{scatter:.2f}"], python, DRAWS)
    assert ok, (julia_values[f"power_b-0.5_s{scatter:.2f}"], python, tolerance)


@pytest.mark.parametrize("a", [0.5, 1.0, 2.0, 3.0])
@pytest.mark.parametrize("scatter", [0.2, 0.35])
def test_nucleation_power_agrees(julia_values, a, scatter):
    key = f"power_a{a:.1f}_s{scatter:.2f}"
    python = analysis.power(RATES, analysis.exponent_from_nucleation(a), scatter, draws=DRAWS, seed=6)
    ok, tolerance = within_noise(julia_values[key], python, DRAWS)
    assert ok, (julia_values[key], python, tolerance)
