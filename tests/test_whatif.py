"""The OCaml engine in whatif/ against the Python analysis: two implementations, one answer.

The engine is built with `opam exec --switch kgr -- dune build --root whatif`. Without it
the tests are skipped, and the reason is printed.
"""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from kgr import analysis

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "whatif" / "_build" / "default" / "bin" / "whatif.exe"
TABLE = ROOT / "data" / "growth_records.csv"
pytestmark = pytest.mark.skipif(not EXE.exists(), reason="OCaml engine not built (see whatif/README.md)")


def run(*args):
    out = subprocess.run([str(EXE), str(TABLE), "--json", *args], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def python_values(size_rule="largest"):
    rows = analysis.read_table(TABLE)
    own = [r for r in rows if r["recipe_origin"] in ("original", "modified_from_cited") and analysis.gives_programme(r)]
    chosen = analysis.primary_sample(own)
    groups = {}
    for r in chosen:
        size = float(r["largest_size_mm"])
        rate, old = groups.get(r["recipe_key"], (float(r["slowest_rate_c_per_h"]), None))
        pick = max if size_rule == "largest" else min
        groups[r["recipe_key"]] = (rate, size if old is None else pick(old, size))
    x = [v[0] for v in groups.values()]; y = [v[1] for v in groups.values()]
    fit = analysis.exponent(x, y)
    return {"n_primary": len(x), "rho": analysis.spearman(x, y), "p_exact": analysis.permutation_p_exact(x, y),
            "p_floor": analysis.smallest_p_closed(x),
            "b": fit.b, "b_lo": fit.interval[0], "b_hi": fit.interval[1]}


def test_literature_numbers_agree():
    ocaml, py = run(), python_values()
    for k, v in py.items():
        assert ocaml[k] == pytest.approx(v, abs=1e-6), k


def test_smallest_size_rule_agrees():
    ocaml, py = run("--set", "size_rule=smallest"), python_values("smallest")
    for k, v in py.items():
        assert ocaml[k] == pytest.approx(v, abs=1e-6), k


def test_design_numbers_agree():
    ocaml = run("--set", "span=400", "--set", "scatter=0.35")
    rates = analysis.design(16, 0.5, 5, 4)
    assert ocaml["furnace_days"] == pytest.approx(analysis.furnace_days(rates, 400), rel=1e-9)
    assert ocaml["design_floor"] == pytest.approx(analysis.smallest_p_closed(rates), rel=1e-9)
    # Two independent simulations with different random numbers: agreement within their noise.
    assert ocaml["power"] == pytest.approx(analysis.power(rates, -0.5, 0.35, draws=8000, seed=4), abs=0.03)
