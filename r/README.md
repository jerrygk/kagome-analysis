# r: the stage 4 statistics in base R

`stage4.R` recomputes the answer to the primary question, whether slower cooling goes with larger reported crystals, from `data/growth_records.csv`, using base R and no packages. It exists as an independent check, since two implementations that agree are better evidence than one that is merely tested.

```bash
Rscript r/stage4.R
```

```bash
Rscript r/stage4.R data/growth_records.csv --json
```

The first prints a short report. The second prints the same numbers as one line of JSON, which `tests/test_r.py` reads.

## What it recomputes

| Quantity | Python | Agreement |
|---|---|---|
| The primary sample of six distinct recipes | `analysis.primary_sample`, `analysis.distinct_recipes` | same six recipes, same rates and sizes |
| Spearman's rho | `analysis.spearman` | to 1e-6 |
| Exact two-sided permutation p value (576 of 720 orderings, p = 0.80) | `analysis.permutation_p_exact` | to 1e-6 |
| Smallest p value the tied rates allow (48/720 ≈ 0.067) | `analysis.smallest_p_closed` | to 1e-6 |
| Exponent b in size ∝ rate^b and its 95 % t interval | `analysis.exponent` | to 1e-6 |
| Range of rho over every reading of the stated sizes, and the smallest p | `analysis.rho_bounds` | to 1e-6 |
| Percentile bootstrap interval for rho | `analysis.bootstrap_interval` | within the noise of resampling (0.05) |

It does not recompute the experiment-design power (see `../julia/`), the capture and recapture estimate, or the agreement figures of the reading. Those stay in Python.

## Walk-through

**Reading the table.** `read.csv(..., colClasses = "character", na.strings = character(0))` reads every cell as text and keeps an empty cell as an empty string. Without this, R would turn empty numeric cells into `NA` and guess column types, and "no value" could be mistaken for a number.

**The primary sample.** One logical vector, `keep`, applies the rules of `schema/ANALYSIS_PLAN.md` in a single expression. A record must be:
- an original or modified recipe for AV₃Sb₅;
- grown from its own flux (self-flux);
- stated with a cooling rate and a numerical size of the crystal as grown;
- free of any implausibility flag.

Records that share a `recipe_key` describe one recipe. Each recipe keeps the rate of its first record and the largest size that any of its records reports.

**Ranks with ties.** Four of the six recipes cool at 2 °C/h. R's `rank()` gives tied values the average of their ranks, which is what `analysis.ranks` does. Spearman's rho is then the ordinary correlation of the ranks (`rho_of_ranks`).

**The exact permutation test.** `orderings(m)` builds all m! orderings recursively: each ordering of m − 1 items is extended by every possible first item. That gives 720 rows for six recipes. The p value is the share of those orderings whose |rho| is at least the observed one. A permutation test needs no assumption about the shape of the data, only that, with no link, every pairing of sizes with rates is equally likely.

**The floor on p.** If the six sizes were in exactly the order of the rates, the result would be as extreme as possible. Even then, the four tied rates let their sizes come in any of 4! = 24 orders with the same rho, and the mirror image doubles the count. That gives p_min = 2 · 1! · 4! · 1! / 6! = 48/720 ≈ 0.067, above 0.05. No data set with these rates could reach significance.

**The exponent.** `qt()` gives Student's t quantile directly. Python computes the same quantity from the incomplete beta function, and the two agree to 1e-6.

**Every reading of the sizes.** A size written as "over 2 × 2 × 0.3 cm³" or "up to 4 × 4 mm²" is a range, not a number. The script tries every strict ordering of the six sizes and keeps an ordering only if values inside the ranges can produce it. From the orderings kept it reports the smallest and largest rho and the smallest p.

**The bootstrap.** Resampling the six recipes 10 000 times gives the spread of rho. R's random numbers differ from NumPy's, so this is the one quantity that agrees only within noise. With six points rho takes few distinct values, so the upper end of the interval jumps between 0.87 and 0.89 depending on the seed alone.
