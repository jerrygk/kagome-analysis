# julia: the experiment-design power in Julia

`power.jl` recomputes how often a controlled series of growths would detect the effect of cooling rate on crystal size, the question of notebook 05 (section 4 onwards) and notebook 06 (section 1). It uses only Julia's standard library (`Random`, `Statistics`, `Printf`).

```bash
julia --startup-file=no julia/power.jl
```

```bash
julia --startup-file=no julia/power.jl --json --draws 8000 --seed 1
```

The first prints a short report. The second prints the numbers as one line of JSON, which `tests/test_julia.py` reads. The test compares the design and the furnace time with Python to 1e-9, and each power within the binomial noise of the two simulations. A slope off by 10 % already falls outside that tolerance.

## What it recomputes

The design is 16 growths at four cooling rates spaced evenly in log from 0.5 to 5 °C/h (0.50, 1.08, 2.32 and 5.00 °C/h), with a span of 300 °C cooled slowly. For that design it gives:

| Quantity | Python | Julia (8000 series) |
|---|---|---|
| Furnace time of the slow steps | `analysis.furnace_days` | 178 furnace days |
| Smallest possible p value, 2 · (4!)⁴ / 16! | `analysis.smallest_p_closed` | 3.2 × 10⁻⁸ |
| Power for b = −0.5 at scatter 0.2, 0.35, 0.42 decades | `analysis.power` | 0.92, 0.48, 0.36 |
| Power for b = −a/3, a = 1, at scatter 0.2 and 0.35 | `analysis.power`, `analysis.exponent_from_nucleation` | 0.60, 0.24 |

The other values of a (0.5, 2 and 3) are in the report and in the test.

## Walk-through

**The model.** Each simulated growth has log₁₀(size) = b · log₁₀(rate) + noise. The noise is normal with a standard deviation called the scatter, measured in decades: a scatter of 0.2 means two growths run with the same programme typically differ by a factor of about 10^0.2 ≈ 1.6 in size. A negative b means slower cooling gives larger crystals. For example, b = −0.5 is the value expected when growth is limited by diffusion. The constant term is left out, because ranks do not depend on it.

**The test applied to each simulated series** is the one used on the literature: Spearman's rho with a two-sided permutation p value. Simulated sizes have no ties, so their ranks are always 1 to 16 in some order. That means the chance distribution of rho depends only on the rates. `null_magnitudes` therefore draws it once, from 20 000 random orderings (`randperm`), and every simulated series is compared with the same sorted list using a binary search (`searchsortedfirst`). The same shortcut is taken in `analysis.null_rhos`.

**Ranks of the simulated sizes.** `invperm(sortperm(v))` gives the rank of each entry of `v`: `sortperm` says which entry comes first, second, and so on, and inverting that permutation says where each entry stands.

**Power** is the share of simulated series with p ≤ 0.05. With 8000 series its standard error is at most √(0.25 / 8000) ≈ 0.006.

**How tied rates set the floor on p.** Four rates with four growths each give 4! orderings within each group that leave rho unchanged. The smallest possible p is therefore 2 · (4!)⁴ / 16!, far below 0.05. With the literature's tied rates the floor was 0.067, which is why no literature sample could reach significance while a designed series can.

## Random numbers

Julia's generator (`Xoshiro`) differs from NumPy's, so the two simulations draw different series and agree only within their noise. Each run with a fixed `--seed` is reproducible on the same Julia version.
