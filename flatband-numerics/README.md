# The kagome flat band, computed four ways

A companion to `../flatband-lean/`. The Lean files prove that the kagome lattice has a flat band. The programs here show what that band looks like and check the same lattice in four more languages, each doing a different job. They are numerical illustrations and checks, not proofs.

| Program | Language | What it does |
|---|---|---|
| `c/kagome_bands.c` | C | The three bands at any wave vector, from a closed formula with no eigenvalue routine |
| `cpp/kagome_states.cpp` | C++ | Writes down the flat-band states one by one and checks them in whole numbers, so with no rounding |
| `matlab/plot_flat_band.m` | MATLAB | Checks the C formula against MATLAB's own eigenvalue routine and draws the figure |
| `cuda/kagome_bands.cu` | CUDA C++ | The bands on an NVIDIA GPU over millions of wave vectors, and the density of states they give |
| `../flatband-lean/check_numerically.py` | Python | Diagonalises the lattice in real space with NumPy |

All five, the four programs in this folder and the Python check beside the Lean files, use the lattice of `../flatband-lean/FlatBand/Honeycomb.lean`: the A site of unit cell $(i, j)$ is joined to the B sites of cells $(i, j)$, $(i-1, j)$ and $(i, j-1)$, and the kagome sites are the bonds.

![The kagome bands and one localised state](figures/kagome_flat_band.png)

## The bands in closed form (C)

For a wave with wave vector $k = (k_1, k_2)$, the amplitude in cell $(i, j)$ is $e^{\mathrm i (k_1 i + k_2 j)}$ times the amplitude in cell $(0, 0)$. The incidence matrix then becomes a $2 \times 3$ matrix for each $k$,

$$
B(k) = \begin{pmatrix} 1 & 1 & 1 \\ 1 & e^{\mathrm i k_1} & e^{\mathrm i k_2} \end{pmatrix},
$$

and the identity proved in Lean holds at each $k$ with the conjugate transpose: $B(k)^\dagger B(k) = 2I + A(k)$, where $A(k)$ is the $3 \times 3$ Bloch matrix of the kagome lattice. The non-zero eigenvalues of $B^\dagger B$ are those of the smaller matrix

$$
B(k)\,B(k)^\dagger = \begin{pmatrix} 3 & \overline{f(k)} \\ f(k) & 3 \end{pmatrix}, \qquad f(k) = 1 + e^{\mathrm i k_1} + e^{\mathrm i k_2},
$$

which are $3 \pm |f(k)|$. A $3 \times 3$ matrix of rank at most 2 also has the eigenvalue 0. So the eigenvalues of $A(k)$ are

$$
-2, \qquad 1 - |f(k)|, \qquad 1 + |f(k)| .
$$

The first does not depend on $k$: that is the flat band. The other two are the two bands of graphene, $\pm|f(k)|$, moved up by one. For the hopping Hamiltonian $H = -tA$ with $t > 0$ the energies are $E = -t\lambda$, so the flat band is at $E = 2t$, the top of the spectrum.

The special points follow from $f$:

| Point | $(k_1, k_2)$ | $\lvert f\rvert$ | Eigenvalues of $A$ | What happens |
|---|---|---|---|---|
| $\Gamma$ | $(0, 0)$ | 3 | $-2, -2, 4$ | a dispersive band touches the flat band |
| K | $(2\pi/3, -2\pi/3)$ | 0 | $-2, 1, 1$ | the two dispersive bands touch: the Dirac point |
| M | $(\pi, 0)$ | 1 | $-2, 0, 2$ | saddle point of both dispersive bands |

The program also builds $A(k)$ entry by entry and checks that $\det(A(k) - \lambda I)$ vanishes at each of the three values, so the algebra above is tested on every run.

## The states themselves (C++)

The Lean proof counts the flat-band states without saying what they are. The C++ program builds them. Walk round a closed loop of the honeycomb lattice with an even number of bonds and give the bonds the amplitudes $+1, -1, +1, -1, \dots$ Every site on the loop then meets one $+1$ and one $-1$, so $B\psi = 0$ and $A\psi = -2\psi$. A loop round one hexagon gives a state that lives on six kagome sites and nowhere else (right panel of the figure): an electron placed there cannot spread, because the amplitudes that would leak to the neighbouring sites cancel in pairs. That is the physical meaning of a flat band.

For each size the program checks $A\psi = -2\psi$ exactly, in whole numbers, for all $mn$ hexagon states and for two loops that wind once round the torus, and it counts how many of them are independent:

| $m$ | $n$ | kagome sites | independent hexagon states | with the two winding loops | $mn$ |
|---|---|---|---|---|---|
| 2 | 2 | 12 | 3 | 5 | 4 |
| 2 | 3 | 18 | 5 | 7 | 6 |
| 3 | 3 | 27 | 8 | 10 | 9 |
| 4 | 5 | 60 | 19 | 21 | 20 |
| 6 | 6 | 108 | 35 | 37 | 36 |
| 12 | 12 | 432 | 143 | 145 | 144 |

The hexagon states alone give $mn - 1$, one fewer than the number of hexagons, because their sum is zero (every bond lies on two hexagons with opposite signs). The two winding loops bring the count to $mn + 1$, which is the number of states NumPy finds at $-2$ for the smaller sizes, and one more than the $mn$ that the Lean theorem guarantees. The count is made modulo a prime, where a rank can only come out too small, so it is a lower bound that happens to meet the number found numerically.

## The density of states on a GPU (CUDA)

The formula above gives the three bands at one wave vector. The density of states, the number of states per unit of energy, needs them at very many wave vectors at once: on an $m \times n$ torus the allowed wave vectors are $k_1 = 2\pi a/m$, $k_2 = 2\pi b/n$, and with $m = n = 4096$ that is about 16.8 million of them, 50 million states. Every wave vector can be computed independently of every other, which is the kind of work a GPU is built for. `cuda/kagome_bands.cu` gives each wave vector its own GPU thread. Each thread evaluates the closed formula, checks that $\det(A(k) - \lambda I)$ vanishes at the three values as the C program does, and adds the three eigenvalues of $A(k)$ to a histogram with bins 0.01 wide. Each block of threads keeps its own histogram in fast shared memory and adds it to the global one at the end, which avoids millions of threads competing for the same counters.

The histogram shows the physics directly:

| Eigenvalue of $A$ | What the density of states does | Why |
|---|---|---|
| $-2$ | a spike holding a third of all states | the flat band: every wave vector contributes one state there |
| $0$ and $2$ | sharp peaks (van Hove singularities) | at the M points the dispersive bands have a saddle point, where $\lvert f\rvert = 1$ |
| $1$ | falls to zero | at the K points the two dispersive bands touch in a cone, where $f = 0$ (the Dirac points) |
| $4$ | the top of the spectrum of $A$ (the bottom in energy) | the upper band at $\Gamma$, where $\lvert f\rvert = 3$ |

The same functions are compiled for the CPU too (`__host__ __device__`), and every run repeats the count on one CPU core and compares the two histograms, so the GPU result is checked each time it is produced. All arithmetic is in double precision. Consumer GPUs run double precision at a small fraction of their single-precision speed, so this is not the fastest way to use the card, but it keeps the GPU and CPU results comparable to $10^{-12}$.

In a run on 16 December 2026 on an NVIDIA GeForce RTX 3060 Laptop GPU (CUDA 13.5, built with MSVC 19.44), every check passed and the GPU and CPU histograms agreed in every bin:

| Torus | States | GPU kernel | One CPU core | States in the bin at −2 |
|---|---|---|---|---|
| 256 × 256 | 196 608 | 0.001 s | 0.020 s | 65 621 (flat band 65 536) |
| 4096 × 4096 | 50 331 648 | 0.086 s | 5.07 s | 16 800 347 (flat band 16 777 216) |
| 8192 × 8192 | 201 326 592 | 0.283 s | 20.5 s | 67 201 391 (flat band 67 108 864) |

The bin at −2 holds slightly more than the flat band, because the lower dispersive band touches the flat band at Γ. The GPU's output was also compared, byte for byte, with independent computations: the bands on the 3 × 3 and 4 × 5 tori are identical to those of the C program, and the densities of states on the 256 × 256, 4096 × 4096 and 8192 × 8192 tori are identical to the same histogram computed with NumPy. The speed-up, 59 times at 4096 × 4096 and 72 times at 8192 × 8192, is against a single CPU core; a CPU using all its cores would narrow it.

Nothing in this project needs a GPU, however: one CPU core does the same count in seconds. The program is a demonstration of the method on a problem whose answer is known exactly.

## How the pieces check one another

- `../tests/test_flatband_numerics.py` compiles both programs and compares the C bands at the wave vectors allowed on an $m \times n$ torus with the real-space spectrum from NumPy, as sorted lists. A different convention for the lattice in either program would make this fail.
- The MATLAB script recomputes every point of the path with `eig` and compares it with the C formula. In the run of 11 December 2026 (MATLAB R2025b, 601 points) the largest difference was $1.4 \times 10^{-12}$, and the flat band found by `eig` varied by less than $3 \times 10^{-15}$ along the path.
- `../tests/test_flatband_cuda.py` builds the CUDA program when `nvcc` and a GPU are present. It compares the GPU bands on small tori with the real-space spectrum from NumPy, compares the density of states on a 256 × 256 torus with a NumPy histogram bin by bin, and checks the spike at −2, the van Hove peaks and the zero at the Dirac points. Without a GPU the tests are skipped.
- The tests were tried against two planted faults, a wrong phase in the C formula and a wrong bond in the C++ hexagon, and failed on both as they should.

## Running it

```bash
make check
```

This builds both programs into `build/`, runs them, and writes the CSV files the figure is drawn from. It needs a C11 compiler and a C++17 compiler. Then, in MATLAB, from the `matlab/` folder:

```matlab
plot_flat_band
```

The CUDA program needs an NVIDIA GPU and the CUDA toolkit, and on Windows also the Visual Studio C++ compiler, which `nvcc` uses for the host code:

```bash
make cuda
```

```bash
build/kagome_bands_cuda dos 4096 4096 > build/dos_4096.csv
```

On Windows, run the same `nvcc` command from a Developer PowerShell for Visual Studio: `nvcc -O2 -arch=native -o build\kagome_bands_cuda.exe cuda\kagome_bands.cu`.

## Limits

- Nothing here is proved. The statement that the band is flat at every $k$ rests, in this folder, on a formula checked numerically at the points sampled; the Lean files prove the counting form of it for a finite lattice.
- The lattice has hopping between nearest neighbours only. In a real kagome metal, hopping between further neighbours, more than one orbital per site and spin–orbit coupling all give the band some width.
