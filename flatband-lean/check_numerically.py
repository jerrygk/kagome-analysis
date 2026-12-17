"""Numerical cross-check of the statements proved in FlatBand/.

Builds the honeycomb lattice on an m x n torus exactly as FlatBand/Honeycomb.lean
defines it, takes its line graph (the kagome lattice), and looks at the spectrum
of the adjacency matrix. A proof assistant checks that a proof is valid; this
script checks that the definitions describe the lattice we mean.

    python check_numerically.py
"""
import itertools

import numpy as np


def honeycomb_edges(m: int, n: int) -> list[tuple[tuple, tuple]]:
    """Bonds of the honeycomb torus: A(i, j) to B(i, j), B(i-1, j), B(i, j-1)."""
    edges = []
    for i, j in itertools.product(range(m), range(n)):
        a = (i, j, 0)
        for b in ((i, j, 1), ((i - 1) % m, j, 1), (i, (j - 1) % n, 1)):
            edges.append((a, b))
    return edges


def line_graph_adjacency(edges: list[tuple[tuple, tuple]]) -> np.ndarray:
    """Two bonds are neighbours when they share a site."""
    size = len(edges)
    adjacency = np.zeros((size, size))
    for p, q in itertools.combinations(range(size), 2):
        if set(edges[p]) & set(edges[q]):
            adjacency[p, q] = adjacency[q, p] = 1
    return adjacency


if __name__ == "__main__":
    print(" m  n  bonds  lowest  highest  states at -2  (m*n)")
    for m, n in [(2, 2), (2, 3), (3, 3), (4, 5), (6, 6)]:
        edges = honeycomb_edges(m, n)
        assert len(set(edges)) == 3 * m * n, "three distinct bonds per unit cell"
        values = np.linalg.eigvalsh(line_graph_adjacency(edges))
        flat = int(np.sum(np.abs(values + 2) < 1e-9))
        assert values.min() > -2 - 1e-9, "no eigenvalue below -2"
        assert flat >= m * n, "at least one flat state per unit cell"
        print(f"{m:2d} {n:2d} {len(edges):6d} {values.min():7.3f} {values.max():8.3f} {flat:13d}  ({m * n})")
