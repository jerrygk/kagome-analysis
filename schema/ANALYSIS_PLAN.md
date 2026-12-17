# Analysis plan for stage 4, fixed before the data were seen

Written on 11 December 2026, before any crystal size or cooling rate had been extracted from the full set of papers. It states one primary question, the statistic that answers it, and what will be reported whatever the answer is. Anything done beyond this plan is reported as exploratory.

## The data that count

- **Unit of analysis: a distinct recipe, not a paper.** Groups reuse one recipe across many papers, so two papers that state the same programme for the same compound are one observation. Records are collapsed on (compound family, method, maximum temperature, slowest cooling rate, final temperature, loading ratio), all as parsed.
- **Only recipes of the paper's own** (`recipe_origin` = `original` or `modified_from_cited`). A cited recipe carries no measurement.
- **Only as-grown sizes** (`size_refers_to` = `as_grown_crystal`). The size used is the largest dimension. "Up to" sizes are best-crystal figures and typical sizes are typical figures; both are used, and the share of each is reported, because they are not the same quantity.
- **Only the self-flux growth of the AV3Sb5 family for the primary question.** Other families and methods are described but not pooled with it.

## The primary question

Is a slower cooling rate (the slowest stage of the programme, in °C per hour) associated with a larger reported as-grown crystal?

**Statistic.** Spearman's rank correlation $\rho$ between the slowest cooling rate and the largest dimension. A rank correlation is used because both quantities are reported coarsely (rates such as 1, 2 and 3 °C/h recur) and span orders of magnitude, and because it does not assume a straight line. A negative $\rho$ means slower cooling goes with larger crystals.

**Uncertainty.** A 95 % interval for $\rho$ from 10,000 bootstrap resamples of the distinct recipes, and a two-sided p-value from 10,000 random permutations of the sizes against the rates. Both need nothing beyond NumPy, and both are checked on simulated data with a known answer before they are applied to the real data.

**Range of rates.** A rate given as a range (2-4 °C/h) enters at its midpoint, and the analysis is repeated with the low and the high ends to show how much the answer depends on that choice.

## What will be reported whatever the result

- The number of papers read, of recipes found, of distinct recipes, and of distinct recipes that have both a rate and an as-grown size: the n behind every number.
- $\rho$, its interval and its p-value, and a plot of every point with its paper named.
- That this is an observational comparison across laboratories. Laboratories differ in furnaces, purity of starting materials, how they choose which crystal to report and how they measure it, and none of this is recorded. An association here is not an effect of the cooling rate.
- How many papers report a failed or partial growth, and what they report.

## Secondary, exploratory

The same statistic for the maximum temperature, and a description of the other families. These are labelled exploratory and are not given p-values in the summary.
