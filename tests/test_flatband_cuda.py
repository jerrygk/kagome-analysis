"""The CUDA program in flatband-numerics/cuda/ against NumPy.

The program needs an NVIDIA GPU, the CUDA toolkit (`nvcc`) and, on Windows, the MSVC
compiler that nvcc uses for host code. Without any of them these tests are skipped,
and the reason is printed. Set NVCC_FLAGS to change the build flags (default
"-O2 -arch=native").
"""
import csv
import importlib.util
import io
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "flatband-numerics" / "cuda" / "kagome_bands.cu"
NVCC = shutil.which("nvcc")
pytestmark = pytest.mark.skipif(NVCC is None, reason="CUDA toolkit (nvcc) not found")

# The bins written into the program: 701 bins of width 0.01 from -2.505, so that the
# special energies -2, 0, 1, 2 and 4 each fall in the middle of a bin.
LOW, WIDTH, BINS = -2.505, 0.01, 701


@pytest.fixture(scope="module")
def program(tmp_path_factory):
    target = tmp_path_factory.mktemp("cuda") / ("kagome_bands_cuda.exe" if os.name == "nt" else "kagome_bands_cuda")
    flags = shlex.split(os.environ.get("NVCC_FLAGS", "-O2 -arch=native"))
    done = subprocess.run([NVCC, *flags, "-o", str(target), str(SOURCE)], capture_output=True, text=True, timeout=600)
    if done.returncode != 0:
        pytest.skip(f"nvcc could not build the program: {done.stderr.strip()[:300]}")
    probe = subprocess.run([str(target), "grid", "1", "1"], capture_output=True, text=True, timeout=120)
    if "CUDA error" in probe.stderr:
        pytest.skip(f"no usable GPU: {probe.stderr.strip()[:200]}")
    return target


@pytest.fixture(scope="module")
def real_space():
    """The NumPy model of the same lattice, from the flat-band folder."""
    spec = importlib.util.spec_from_file_location("check_numerically", ROOT / "flatband-lean" / "check_numerically.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_csv(program, *arguments):
    done = subprocess.run([str(program), *arguments], capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stderr
    return list(csv.DictReader(io.StringIO(done.stdout))), done.stderr


@pytest.mark.parametrize("m, n", [(2, 2), (3, 3), (4, 5)])
def test_gpu_bands_match_real_space(program, real_space, m, n):
    rows, _ = run_csv(program, "grid", str(m), str(n))
    from_gpu = sorted(float(row[band]) for row in rows for band in ("flat", "lower", "upper"))
    adjacency = real_space.line_graph_adjacency(real_space.honeycomb_edges(m, n))
    from_numpy = sorted(np.linalg.eigvalsh(adjacency))
    assert len(from_gpu) == len(from_numpy) == 3 * m * n
    assert np.allclose(from_gpu, from_numpy, atol=1e-9)


def numpy_histogram(m, n):
    a, b = np.meshgrid(np.arange(m), np.arange(n), indexing="ij")
    size = np.abs(1 + np.exp(2j * np.pi * a / m) + np.exp(2j * np.pi * b / n)).ravel()
    values = np.concatenate([np.full(size.size, -2.0), 1 - size, 1 + size])
    index = np.clip(np.floor((values - LOW) / WIDTH).astype(int), 0, BINS - 1)
    return np.bincount(index, minlength=BINS)


def bin_of(value):
    return int(np.floor((value - LOW) / WIDTH))


def test_density_of_states_matches_numpy_and_the_physics(program):
    m = n = 256
    rows, summary = run_csv(program, "dos", str(m), str(n))
    gpu = np.array([int(row["count"]) for row in rows])
    assert len(gpu) == BINS and gpu.sum() == 3 * m * n
    # Values within rounding of a bin edge may fall on either side.
    assert np.abs(gpu - numpy_histogram(m, n)).max() <= 2, summary
    # The flat band: all m n of its states in the bin at -2.
    assert gpu[bin_of(-2)] >= m * n

    def around(energy, half=3):
        i = bin_of(energy)
        return gpu[i - half:i + half + 1].mean()

    # Van Hove peaks at 0 and 2 (the M points), well above the density 0.3 away.
    for peak in (0.0, 2.0):
        assert around(peak) > 1.5 * max(around(peak - 0.3), around(peak + 0.3))
    # The Dirac points (K) at 1: the density falls almost to zero.
    assert around(1.0) < 0.1 * min(around(0.5), around(1.5))
