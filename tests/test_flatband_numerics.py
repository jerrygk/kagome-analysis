"""The C, C++ and NumPy descriptions of the kagome lattice must agree.

The C program works in momentum space with a closed formula. NumPy diagonalises the
lattice in real space. If the two used different conventions for the lattice, their
spectra would differ, so comparing them is the test that ties the pieces together.

These tests need a C and a C++ compiler and are skipped without one. Set the
environment variables CC and CXX to choose the compilers.
"""
import csv
import importlib.util
import io
import os
import shlex
import subprocess
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

ROOT = Path(__file__).resolve().parents[1]
NUMERICS = ROOT / "flatband-numerics"


def compile_program(tmp_path_factory, variable, default, flags, source):
    compiler = shlex.split(os.environ.get(variable, default))
    target = tmp_path_factory.mktemp("build") / source.stem
    try:
        done = subprocess.run([*compiler, *flags, str(source), "-o", str(target), "-lm"],
                              capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as error:
        pytest.skip(f"no working compiler ({error})")
    if done.returncode != 0:
        pytest.skip(f"no working compiler: {done.stderr.strip()[:200]}")
    return target


@pytest.fixture(scope="module")
def bands_program(tmp_path_factory):
    return compile_program(tmp_path_factory, "CC", "cc", ["-std=c11", "-O2"], NUMERICS / "c" / "kagome_bands.c")


@pytest.fixture(scope="module")
def states_program(tmp_path_factory):
    return compile_program(tmp_path_factory, "CXX", "c++", ["-std=c++17", "-O2"],
                           NUMERICS / "cpp" / "kagome_states.cpp")


@pytest.fixture(scope="module")
def real_space():
    """The NumPy model of the same lattice, from the flat-band folder."""
    spec = importlib.util.spec_from_file_location("check_numerically", ROOT / "flatband-lean" / "check_numerically.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_csv(program, *arguments):
    done = subprocess.run([str(program), *arguments], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return list(csv.DictReader(io.StringIO(done.stdout)))


@pytest.mark.parametrize("m, n", [(2, 2), (2, 3), (3, 3), (4, 5)])
def test_momentum_space_and_real_space_give_the_same_spectrum(bands_program, real_space, m, n):
    rows = run_csv(bands_program, "grid", str(m), str(n))
    assert len(rows) == m * n
    from_c = sorted(float(row[band]) for row in rows for band in ("flat", "lower", "upper"))
    adjacency = real_space.line_graph_adjacency(real_space.honeycomb_edges(m, n))
    from_numpy = sorted(np.linalg.eigvalsh(adjacency))
    assert len(from_c) == len(from_numpy) == 3 * m * n
    assert np.allclose(from_c, from_numpy, atol=1e-9)


def test_high_symmetry_points(bands_program):
    rows = run_csv(bands_program, "path", "50")

    def bands_at(index):
        return [pytest.approx(float(rows[index][band]), abs=1e-9) for band in ("flat", "lower", "upper")]

    assert bands_at(0) == [-2, -2, 4]      # Gamma: a dispersive band touches the flat band
    assert bands_at(50) == [-2, 1, 1]      # K: the two dispersive bands touch (Dirac point)
    assert bands_at(100) == [-2, 0, 2]     # M
    assert bands_at(150) == [-2, -2, 4]    # back at Gamma
    assert all(float(row["flat"]) == -2.0 for row in rows)
    distances = [float(row["distance"]) for row in rows]
    assert distances == sorted(distances)
    # |Gamma K| = 4 pi / 3, |K M| = 2 pi / 3, |M Gamma| = 2 pi / sqrt(3), lattice spacing 1
    assert distances[50] == pytest.approx(4 * np.pi / 3)
    assert distances[100] - distances[50] == pytest.approx(2 * np.pi / 3)
    assert distances[150] - distances[100] == pytest.approx(2 * np.pi / np.sqrt(3))


def test_the_bands_program_rejects_bad_arguments(bands_program):
    done = subprocess.run([str(bands_program), "grid", "0", "3"], capture_output=True, text=True, timeout=60)
    assert done.returncode != 0


@pytest.mark.parametrize("m, n", [(2, 2), (3, 3), (4, 5)])
def test_localised_states_are_exact_and_counted(states_program, real_space, m, n):
    done = subprocess.run([str(states_program), str(m), str(n)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    fields = done.stdout.strip().splitlines()[-1].split()
    bonds, states, all_flat, rank_hexagons, rank_all = int(fields[2]), int(fields[3]), fields[4], int(fields[5]), int(fields[6])
    assert bonds == 3 * m * n
    assert states == m * n + 2
    assert all_flat == "yes"
    # the hexagon states add up to zero, so at most m n - 1 of them are independent
    assert rank_hexagons == m * n - 1
    # and with the two winding loops the count equals what NumPy finds at -2
    values = np.linalg.eigvalsh(real_space.line_graph_adjacency(real_space.honeycomb_edges(m, n)))
    assert rank_all == int(np.sum(np.abs(values + 2) < 1e-9)) == m * n + 1


def test_the_drawn_state_is_one_hexagon(states_program, tmp_path):
    target = tmp_path / "state.csv"
    done = subprocess.run([str(states_program), "--state", str(target)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0
    with open(target, newline="") as handle:
        rows = [(float(r["x"]), float(r["y"]), int(r["amplitude"])) for r in csv.DictReader(handle)]
    occupied = [row for row in rows if row[2] != 0]
    assert len(rows) == 48 and len(occupied) == 6
    assert sum(row[2] for row in occupied) == 0
    centre = np.mean([[x, y] for x, y, _ in occupied], axis=0)
    # six sites on a circle of radius one half, with the sign alternating round it
    assert all(np.hypot(x - centre[0], y - centre[1]) == pytest.approx(0.5) for x, y, _ in occupied)
    ordered = sorted(occupied, key=lambda row: np.arctan2(row[1] - centre[1], row[0] - centre[0]))
    assert all(ordered[k][2] == -ordered[k - 1][2] for k in range(6))
