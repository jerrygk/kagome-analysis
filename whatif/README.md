# whatif: the analysis as an incremental computation

This folder holds a second implementation of the project's statistics in OCaml, arranged as a computation graph with Jane Street's [Incremental](https://github.com/janestreet/incremental) library (MIT licence, v0.17.0).

## Why it exists

Every conclusion of the project rests on a chain of choices:

- which records enter the primary sample,
- which size a recipe takes when several papers use it,
- and, for the experiment design, the effect, the scatter, the rates and the temperature span.

Incremental keeps each derived number as a node of a graph that depends on these inputs, and `stabilize` recomputes only the nodes downstream of an input that changed. The engine therefore answers a "what if" question by rerunning exactly the part of the analysis that the question touches. Each node counts its own recomputations, which shows the dependency structure.

```
whatif/_build/default/bin/whatif.exe data/growth_records.csv --demo
first stabilize recomputed: primary, rho, p_exact, floor, exponent, design_rates, furnace_days, design_floor, power

span = 400                   recomputed: furnace_days
scatter = 0.35               recomputed: power
size rule = smallest         recomputed: primary, rho, p_exact, floor, exponent
levels = 3                   recomputed: design_rates, furnace_days, design_floor, power
```

Changing the temperature span updates the furnace time and nothing else. The power simulation, which is the costly node, reruns only when the design, the effect or the scatter changes.

The second reason is a check. The engine computes the rank correlation, its exact permutation p value, the floor, the exponent with its interval, the furnace time and the power, and `../tests/test_whatif.py` compares these with the Python analysis. The bootstrap interval, the capture and recapture estimate and the accuracy figures are computed in Python only. The OCaml and Python values agree to 10⁻⁶ for everything deterministic, and within simulation noise for the power, which uses different random numbers.

## The graph

| Input (`--set name=value`) | Meaning |
|---|---|
| `drop_flagged=true` | leave out records flagged with an implausible rate, size or temperature |
| `size_rule=largest` | the size a recipe group takes, `largest` (as in the analysis) or `smallest` |
| `n=16`, `low=0.5`, `high=5`, `levels=4` | the design: growths, and rates spaced evenly in log from low to high |
| `span=300` | temperature span of the slow step in °C |
| `effect=-0.5`, `scatter=0.2` | the exponent b and the scatter between repeats in decades |

| Output | Depends on |
|---|---|
| `n_primary`, `rho`, `p_exact`, `p_floor`, `b`, `b_lo`, `b_hi` | the table and the filter |
| `design_floor` | the design |
| `furnace_days` | the design and the span |
| `power` | the design, the effect and the scatter |

`p_floor` is the closed form 2∏tⱼ!/n!, `b` with `b_lo` and `b_hi` is the exponent in size ∝ rate^b with its 95 % Student t interval, and `power` uses one shared chance distribution for the permutation test, as in `analysis.power`.

## Build and run

OCaml 5.5.2 with dune and incremental v0.17.0 live in an opam switch called `kgr`, which the first two commands create.

```bash
opam switch create kgr ocaml-base-compiler.5.5.2
```

```bash
opam install --switch kgr --yes dune incremental.v0.17.0
```

```bash
opam exec --switch kgr -- dune build --root whatif -j 8
```

```bash
whatif/_build/default/bin/whatif.exe data/growth_records.csv --set size_rule=smallest --set span=400
```

`--json` prints the outputs as one line of JSON, and `--demo` changes one input at a time and reports what recomputed.

## Files

| File | What it does |
|---|---|
| `src/csv.ml` | reads the growth table, with quoted fields |
| `src/stats.ml` | ranks with ties, Spearman, the closed form floor, Student t, the exponent fit, design rates, furnace time and power |
| `src/model.ml` | the Incremental graph, with a recomputation counter per node |
| `bin/whatif.ml` | the command line |
