# Why the kagome lattice must have a flat band

A separate companion piece. It shares a subject with the data set and nothing else, and it is not part of the data pipeline.

**Status: the main statements are proved in Lean 4.** The proofs are in `FlatBand/`, they contain no `sorry`, and Lean reports that they rest on its three standard axioms only.

## The statement

Take a finite graph $G$ with vertex set $V$ and edge set $E$, and let $L(G)$ be its line graph: the vertices of $L(G)$ are the edges of $G$, and two of them are joined when the edges share an endpoint. The kagome lattice is the line graph of the honeycomb lattice.

Let $B$ be the $|V| \times |E|$ incidence matrix of $G$, with $B_{ve} = 1$ when vertex $v$ is an end of edge $e$ and $0$ otherwise. Then

$$
B^{\mathsf T} B = 2I + A_{L(G)}, \qquad B B^{\mathsf T} = D + A_G ,
$$

where $A$ denotes an adjacency matrix and $D$ the diagonal matrix of degrees. The first identity holds because an edge has exactly two ends (the diagonal) and two different edges of a simple graph share at most one vertex (the off-diagonal).

Two consequences follow.

1. $A_{L(G)} + 2I = B^{\mathsf T} B$ is positive semidefinite, so every eigenvalue of a line graph is at least $-2$.
2. $B^{\mathsf T} B$ is an $|E| \times |E|$ matrix of rank at most $|V|$, so its kernel has dimension at least $|E| - |V|$. Every vector in that kernel is an eigenvector of $A_{L(G)}$ with eigenvalue exactly $-2$.

For the honeycomb lattice with $N$ unit cells and periodic boundaries, $|V| = 2N$ and $|E| = 3N$, so the kagome lattice has at least $N$ independent states at eigenvalue $-2$: one per unit cell, which is a whole band with no dispersion. For the hopping Hamiltonian $H = -t\,A$ with $t > 0$ the flat band lies at $E = 2t$, the top of the spectrum.

The flatness comes from counting alone. It needs no symmetry and no fine tuning, and it holds for the line graph of any graph with more edges than vertices.

A refinement, not proved in Lean: the honeycomb lattice is connected and bipartite, and for such a graph the rank of $B$ is $|V| - 1$, so the multiplicity is $N + 1$. The extra state is the point where a dispersive band touches the flat band.

## What is proved in Lean

`FlatBand/LineGraph.lean`, for any finite simple graph $G$:

| Theorem | Statement |
|---|---|
| `transpose_mul_self` | $B^{\mathsf T} B = 2I + A_{L(G)}$ |
| `lineAdj_add_two_posSemidef` | $A_{L(G)} + 2I$ is positive semidefinite |
| `neg_two_le_of_eigenvector` | if $A_{L(G)}\,x = \mu x$ with $x \neq 0$, then $\mu \ge -2$ |
| `ker_edgeInc_le_flatSpace` | every $x$ with $Bx = 0$ satisfies $A_{L(G)}\,x = -2x$ |
| `card_edges_le_finrank_flatSpace_add_card` | $\lvert E\rvert \le \dim(\text{eigenspace at } {-2}) + \lvert V\rvert$ |
| `card_le_two_mul_finrank_flatSpace_of_cubic` | if every vertex has three neighbours, $\lvert V\rvert \le 2\,\dim(\text{eigenspace at } {-2})$ |

`FlatBand/Honeycomb.lean` defines the honeycomb lattice on an $m \times n$ torus, proves that every site has three neighbours when $m, n \ge 2$ (`honeycomb_cubic`), and concludes with `kagome_flat_band`:

$$
m\,n \le \dim\bigl(\text{eigenspace of } A_{L(\text{honeycomb})} \text{ at } {-2}\bigr) \qquad (m, n \ge 2).
$$

Three things to know when reading these.

- The bound on the dimension is written as a sum, $\lvert E\rvert \le \dim + \lvert V\rvert$, and not as $\dim \ge \lvert E\rvert - \lvert V\rvert$, because subtraction of natural numbers in Lean stops at zero.
- The kagome lattice is *defined* here as the line graph of the honeycomb lattice. The files do not build the kagome lattice from its own coordinates and prove the two descriptions equal.
- The condition $m, n \ge 2$ is needed. On a torus with a side of length 1, two of the three neighbours of a site coincide, and a simple graph cannot hold a double bond.

None of this is new mathematics. The identity and its consequences are standard results of spectral graph theory, and the flat band of the kagome lattice is well known. This piece is a formalisation of them. Mathlib v4.36.0 has the incidence matrix, the line graph, the other product $B B^{\mathsf T} = D + A_G$ and the diagonal of $B^{\mathsf T} B$; the full identity for $B^{\mathsf T} B$ with the line graph was not found in that version, and it and everything after it were written for this piece. No search was made for formalisations of the same result outside Mathlib.

Not proved: the refinement above (multiplicity $N + 1$ for a connected bipartite graph), and the statement that the band is flat in momentum space, which needs Bloch's theorem. The counting statement is the finite-lattice form of it.

## Checking it

The files were checked with Lean 4.36.0 against Mathlib v4.36.0, by compiling each file with `lean` against a copy of Mathlib that was already built. `lake build` has not been run in this folder. It should give the same result, since `lean-toolchain`, `lakefile.toml` and `lake-manifest.json` pin the same versions, but that has not been tried, and the first run downloads several gigabytes.

```bash
lake exe cache get
```

```bash
lake build
```

`check_numerically.py` is an independent check of the definitions, not of the proofs. It builds the same honeycomb torus with NumPy, forms the line graph and diagonalises it. For the five sizes tried, from $2 \times 2$ to $6 \times 6$, the lowest eigenvalue is $-2$, the highest is $4$, and the eigenvalue $-2$ occurs $mn + 1$ times: the $mn$ states of the theorem and the one extra state of the refinement.
