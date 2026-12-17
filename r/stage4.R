# Stage 4 again, in base R: crystal size against cooling rate for the primary sample.
#
#   Rscript r/stage4.R [data/growth_records.csv] [--json]
#
# This script recomputes, with no package beyond base R, the numbers that
# src/kgr/analysis.py and notebooks 04 and 05 give for the primary question:
# which records enter the primary sample, Spearman's rho, the exact two sided
# permutation p value, the smallest p value the tied rates allow, the exponent b
# in size ~ rate^b with its Student t interval, the range of rho over every
# reading of the stated sizes, and a percentile bootstrap interval for rho.
# tests/test_r.py compares every number with the Python analysis: the
# deterministic ones to 1e-6, the bootstrap within the noise of its resampling.

args <- commandArgs(trailingOnly = TRUE)
as_json <- "--json" %in% args
paths <- args[!startsWith(args, "--")]
table_path <- if (length(paths) > 0) paths[1] else "data/growth_records.csv"

# ---------------------------------------------------------------- the sample
# Every column is read as text, and an empty cell stays an empty string, as in
# the Python reader, so that "no value" is never confused with zero.
rows <- read.csv(table_path, colClasses = "character", na.strings = character(0),
                 check.names = FALSE, fileEncoding = "UTF-8")

flags_of <- function(text) strsplit(text, ";", fixed = TRUE)[[1]]
implausible <- c("rate_implausible", "size_implausible", "max_temperature_implausible")

# The rules of the analysis plan (analysis.primary_sample): an original or
# modified recipe for AV3Sb5, grown from its own flux, with a stated cooling
# rate and a numerical size of the crystal as grown, and no implausibility flag.
keep <- rows$recipe_origin %in% c("original", "modified_from_cited") &
  rows$family == "AV3Sb5" & rows$method == "self_flux" &
  rows$size_refers_to == "as_grown_crystal" & rows$largest_size_mm != "" &
  rows$slowest_rate_c_per_h != "" &
  !vapply(rows$checks_failed, function(f) any(flags_of(f) %in% implausible), logical(1))
chosen <- rows[keep, ]

# Records that share a recipe key describe one recipe (analysis.distinct_recipes):
# the recipe keeps the rate of its first record and the largest size any of its
# records reports.
keys <- unique(chosen$recipe_key)
rate <- numeric(0); size <- numeric(0); paper <- character(0)
for (key in keys) {
  group <- chosen[chosen$recipe_key == key, ]
  rate <- c(rate, as.numeric(group$slowest_rate_c_per_h[1]))
  size <- c(size, max(as.numeric(group$largest_size_mm)))
  paper <- c(paper, if (group$arxiv_id[1] != "") group$arxiv_id[1] else group$doi[1])
}
n <- length(rate)

# ---------------------------------------------------------------- rank tools
# rank() gives tied values the average of their ranks, as analysis.ranks does.
rho_of_ranks <- function(rx, ry) {
  a <- rx - mean(rx); b <- ry - mean(ry)
  d <- sqrt(sum(a^2) * sum(b^2))
  if (d > 0) sum(a * b) / d else 0
}
spearman <- function(x, y) rho_of_ranks(rank(x), rank(y))

# Every ordering of 1..m, one per row (m! rows).
orderings <- function(m) {
  if (m == 1) return(matrix(1L, 1, 1))
  smaller <- orderings(m - 1)
  do.call(rbind, lapply(seq_len(m), function(first)
    cbind(first, ifelse(smaller >= first, smaller + 1L, smaller))))
}
all_orders <- orderings(n)

# ---------------------------------------------------------------- the test
rho <- spearman(rate, size)

# Exact two sided permutation p value: the share of all n! pairings of the
# observed sizes with the rates whose |rho| is at least the observed one.
rx <- rank(rate)
shuffled <- apply(all_orders, 1, function(o) abs(rho_of_ranks(rx, rank(size[o]))))
p_exact <- mean(shuffled >= abs(rho) - 1e-12)

# The smallest p value any untied sizes could reach with these rates:
# 2 * prod(t_j!) / n!, where t_j counts the rates in each group of equal value.
p_floor <- 2 * prod(factorial(table(rate))) / factorial(n)

# ---------------------------------------------------------------- the exponent
# Least squares slope of log10(size) on log10(rate), with its 95 % t interval.
lx <- log10(rate); ly <- log10(size)
sxx <- sum((lx - mean(lx))^2)
b <- sum((lx - mean(lx)) * (ly - mean(ly))) / sxx
a <- mean(ly) - b * mean(lx)
s <- sqrt(sum((ly - a - b * lx)^2) / (n - 2))
half <- qt(0.975, n - 2) * s / sqrt(sxx)

# ---------------------------------------------------------------- every reading of the sizes
# Each stated size allowed anywhere in the range its words permit (notebook 05,
# section 9): "over 2 x 2 x 0.3 cm3", with the typical 2 mm of a second paper using the same recipe, becomes (2, Inf), "up to 4 x 4 mm2" becomes (0, 4).
ranges <- list("2012.09097" = c(1, 3), "2103.09188" = c(2, Inf), "2107.02688" = c(0, 4),
               "2211.04570" = c(2, 10), "2308.04128" = c(2, 2), "2411.05611" = c(0.25, 0.25))
low <- vapply(paper, function(p) ranges[[p]][1], numeric(1))
high <- vapply(paper, function(p) ranges[[p]][2], numeric(1))

# Each row of all_orders lists the sizes from smallest to largest. An ordering
# counts if values inside the ranges can realise it: give each size in turn the
# smallest value that its range and the previous size allow.
null <- apply(all_orders, 1, function(o) { r <- integer(n); r[o] <- seq_len(n); rho_of_ranks(rx, r) })
feasible <- apply(all_orders, 1, function(o) {
  value <- -Inf
  for (i in o) {
    value <- max(value + 1e-9, low[i])
    if (value > high[i]) return(FALSE)
  }
  TRUE
})
rho_low <- min(null[feasible]); rho_high <- max(null[feasible])
p_best <- min(vapply(null[feasible], function(r) mean(abs(null) >= abs(r) - 1e-12), numeric(1)))

# ---------------------------------------------------------------- bootstrap
# Percentile interval: resample the six recipes with replacement 10 000 times,
# skip resamples in which every rate or every size is equal, and take the 2.5 %
# and 97.5 % points (type 7, the same rule as NumPy's percentile). R's random
# numbers differ from NumPy's, so this agrees with Python only within noise.
set.seed(0)
boot <- numeric(0)
for (i in seq_len(10000)) {
  pick <- sample.int(n, n, replace = TRUE)
  if (diff(range(rate[pick])) == 0 || diff(range(size[pick])) == 0) next
  boot <- c(boot, spearman(rate[pick], size[pick]))
}
interval <- quantile(boot, c(0.025, 0.975), type = 7, names = FALSE)

# ---------------------------------------------------------------- report
values <- c(n_primary = n, rho = rho, p_exact = p_exact, p_floor = p_floor,
            b = b, b_lo = b - half, b_hi = b + half,
            rho_low = rho_low, rho_high = rho_high, p_best = p_best,
            boot_lo = interval[1], boot_hi = interval[2])
if (as_json) {
  cat("{", paste(sprintf('"%s": %.17g', names(values), values), collapse = ", "), "}\n", sep = "")
} else {
  cat(sprintf("%d recipes in the primary sample, rates %s degC/h\n", n, paste(sort(rate), collapse = ", ")))
  cat(sprintf("rho = %+.2f, exact p = %.2f, smallest possible p = %.3f\n", rho, p_exact, p_floor))
  cat(sprintf("bootstrap 95 %% interval for rho: [%+.2f, %+.2f]\n", interval[1], interval[2]))
  cat(sprintf("exponent b = %+.2f, 95 %% interval [%+.1f, %+.1f]\n", b, b - half, b + half))
  cat(sprintf("over every reading of the sizes: rho in [%+.2f, %+.2f], p never below %.2f\n",
              rho_low, rho_high, p_best))
}
