# Kagome growth records

An open record of published flux-growth recipes for kagome metals, in a format that can also record failed growths.

**Status.** Work on this project began in March 2026. Stages 1 to 4 have been run once. 677 candidate papers were found and 510 have an open preprint. Of those, 30 form a hand-labelling sample (the gold sample of the notebooks) and are kept apart; of the other 480, 305 had a growth passage and were read, and 175 had none and were recorded as describing no growth. The table holds 327 recipe records from 254 papers: 115 state at least one number of a programme of their own (82 distinct recipes), and most of the rest cite a recipe from another paper. Against reference labels for the 30-paper sample, the reading agreed on whether each paper has a growth paragraph (30 of 30, 22 of which have one) and found every stated cooling rate and maximum temperature (14 of 14), and 6 of 7 numerical crystal sizes; all 14 papers with a programme come from the half of the sample that text patterns had flagged, and the random half contains none. The reference labels were made by a second language model reading the full texts, blind to the first reading, and stand in for the hand labels the design calls for; these figures are agreement with that reading, not accuracy against a person.

**What the data say about crystal size.** Very little. Only six distinct self-flux recipes for AV₃Sb₅ state both a cooling rate and a numerical size of the crystals they grew, and four of the six cool at the same 2 °C/h. With six points, each checked against its paper, the rank correlation between rate and size is −0.26, with a 95 % interval from −0.95 to +0.89, so the published record cannot say whether slower cooling gives larger crystals. The reasons are properties of the literature: most papers cite a recipe from the same few papers, most records state no crystal size at all (224 of 327, against 83 with a number and 20 in words only), cooling rates cluster at 1 to 3 °C/h, and no paper reports a growth that failed. The format can hold failed growths; the papers do not supply them.

## Why

Computational searches now propose new crystals by the million, and growing a single crystal of any one of them still takes weeks of trial and error. The knowledge needed for that sits in the methods paragraphs of papers, where it is hard to compare, and in laboratory notebooks, where failed attempts stay unpublished. This project collects the published flux-growth recipes for one family of materials, the AM₃X₅ kagome metals (AV₃Sb₅ with A = K, Rb, Cs, CsCr₃Sb₅, and ATi₃Bi₅), into one checked table, in a format that records a failed or partial growth as carefully as a successful one.

## Stages

1. **Collect papers** by keyword search (Crossref, arXiv, Semantic Scholar) and by following citations (OpenAlex), join each preprint to its journal version, and keep the papers that name a target compound.
2. **Extract recipes.** Each paper is cut to its growth passages (`kgr.passages`) and read by a language model following fixed instructions (`schema/EXTRACTION_PROMPT.md`) into the columns of the hand-labelling sheet. Answers that break a rule are rejected and read again, never edited. Accuracy is to be measured against a hand-labelled sample with tolerances fixed in advance (`schema/SCORING.md`, `python -m kgr.score`). The hand labels have not been made yet, so for now the reading is compared only with reference labels made by a second language model (see Status).
3. **Build the data set.** `python -m kgr.records` parses every value into one unit, validates each record against `schema/growth_record.schema.json`, and flags what looks wrong without changing it.
4. **Analyse** crystal size against cooling rate, as fixed in `schema/ANALYSIS_PLAN.md` before the recipes were read in stage 2 (the text patterns of stage 1 had already picked up some rates and sizes): Spearman's rank correlation on distinct recipes, with a bootstrap interval and a permutation test, checked first on simulated data.

## Layout

| Folder | Contents |
|---|---|
| `src/kgr/` | The code. Each module opens with an explanation of why it exists |
| `tests/` | Tests that run offline on saved answers from the search services |
| `schema/` | The growth-record format (draft) with an example |
| `data/` | Tables of facts: `papers.csv`, `growth_records.csv` and `.jsonl`, `recipe_citations.csv`, `papers_read.csv`. `extended_journal/` adds the open journal papers with no arXiv preprint. No text of any paper is stored beyond short phrases that state a value, such as a cooling programme or a crystal size |
| `notebooks/` | Explained notebooks, in stage order |
| `sql/` | The paper list as a SQLite database: schema with constraints, and named queries |
| `flatband-lean/` | A separate companion piece: a Lean 4 proof that the kagome lattice has a flat band |
| `flatband-numerics/` | The same lattice in C, C++, MATLAB and CUDA: the bands, the localised states, a figure, and the density of states on a GPU |
| `whatif/` | The rank correlation, its exact p value, the exponent and the experiment design again in OCaml (the bootstrap interval, the capture and recapture estimate and the accuracy figures are computed in Python only), as a dependency graph on Jane Street's Incremental: change an assumption and only the numbers that depend on it are recomputed. The tests compare it with the Python analysis |
| `r/` | The stage 4 statistics again in base R: the primary sample, Spearman's rho, the exact permutation p value, the exponent and the range of rho over every reading of the sizes. The tests compare it with the Python analysis |
| `julia/` | The experiment-design power of notebooks 05 and 06 again in Julia, compared with Python within the noise of the simulations |

## Running stage 1

Python 3.11 or 3.12, and `pdftotext` from poppler for the text step. Stage 1 itself uses only the standard library.

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
```

```bash
.venv/bin/python -m pytest -q
```

```bash
.venv/bin/python -m kgr.collect
```

```bash
.venv/bin/python -m kgr.texts
```

`kgr.collect` writes `data/papers.csv`. `kgr.texts` fetches the text of every candidate preprint into a local cache and writes `data/fulltext_signals.csv`, which holds what simple text patterns found (a cooling rate, a crystal size, a recipe cited from elsewhere) and no text. It takes about an hour and a half at the pace arXiv asks for, and can be stopped and resumed.

Requests are cached, limited to the speed each service asks for, and sent with a generic user agent. If a network proxy cuts downloads short, set `KGR_HTTP=curl` to use curl for the transfers.

## Running stages 3 and 4

The answers of stage 2 are not part of this repository, because they sit next to the cached paper text. From them:

```bash
.venv/bin/python -m kgr.records
```

writes the tables in `data/`, and notebooks `03_growth_table.ipynb` and `04_crystal_size.ipynb` read those tables. Notebook `05_experiment_design.ipynb` asks what controlled series of growths could answer the question, gives the smallest possible p value in closed form, the exponent b in size ∝ rate^b, and the range of rho over every reading of the stated sizes.

The second implementation in OCaml needs opam with a switch holding dune and incremental, as described in `whatif/README.md`.

```bash
opam exec --switch kgr -- dune build --root whatif
```

The checks in R and Julia need only base R and Julia's standard library, and each prints a short report:

```bash
Rscript r/stage4.R
```

```bash
julia --startup-file=no julia/power.jl
```

## Proposing the next growth: a demonstration

Bayesian optimisation proposes the next growth from the outcomes so far. It needs a series of growths from one furnace, measured on one scale, so it is not run on the literature table. `src/kgr/propose.py` writes a Gaussian process and expected improvement out in PyTorch, checks them against NumPy, and notebook `07_proposing_the_next_growth.ipynb` tests the proposer on simulated furnaces whose best cooling rate is known, against the fixed grid of notebook 05. On this one-setting problem, where the value barely changes near the best rate while single growths scatter much more, it does not choose better than the grid, and with the larger scatter it does worse. The notebook explains why. PyTorch is an optional extra:

```bash
.venv/bin/pip install -e ".[ml]"
```


## Use of sources

Only bibliographic facts and facts extracted from recipes are stored. Paper text is read from open-access sources, kept in a local cache that is not part of this repository, and never redistributed. Each record points to where in its source the recipe is found.

## Licence and citation

The code is released under the MIT licence (`LICENSE`). The tables in `data/` are released under the Creative Commons Attribution 4.0 International licence (`data/LICENSE.md`). If you use the data, please cite this repository as described in `CITATION.cff`.

Bibliographic metadata was retrieved from Crossref, arXiv, OpenAlex and Semantic Scholar. Crossref, arXiv and OpenAlex provide it as facts or under CC0; this project is not endorsed by any of these services.

This repository is the public release of work developed in a private repository. The development history is not included.
