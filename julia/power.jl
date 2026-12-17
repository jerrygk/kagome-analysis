# The experiment-design power of notebooks 05 and 06, again in Julia.
#
#   julia julia/power.jl [--json] [--draws N] [--seed S]
#
# A controlled series of 16 growths at four cooling rates from 0.5 to 5 degC/h
# is simulated many times under the model log10(size) = b * log10(rate) + noise,
# and each simulated series is tested with the same test as the literature:
# Spearman's rho with a two sided permutation p value. The power is the share
# of series in which p <= 0.05. Only Julia's standard library is used.
# tests/test_julia.py compares the deterministic numbers with Python to 1e-9
# and each power within the binomial noise of the two simulations.

using Printf
using Random
using Statistics

# ---------------------------------------------------------------- the design
"`n` growths over `levels` rates, evenly spaced in log from `low` to `high`, lowest first (analysis.design)."
function design(n, low, high, levels)
    values = levels > 1 ? exp.(range(log(low), log(high), length=levels)) : [low]
    return [values[mod(i, levels) + 1] for i in 0:n-1]
end

"Furnace time, in days, of the slow cooling steps: span / rate summed over the growths."
furnace_days(rates, span) = sum(span ./ rates) / 24

"Smallest two sided permutation p value any untied sizes could give: 2 prod(t_j!) / n!."
function smallest_p(rates)
    counts = [count(==(r), rates) for r in unique(rates)]
    return 2 * prod(factorial.(big.(counts))) / factorial(big(length(rates)))
end

"Exponent b in size ~ rate^b when N ~ rate^a crystals share a fixed crystallised mass (notebook 06)."
exponent_from_nucleation(a) = -a / 3

# ---------------------------------------------------------------- the test
"Ranks from 1 to n, tied values given the average of their ranks (analysis.ranks)."
function ranks(values)
    order = sortperm(values)
    r = similar(values, Float64)
    r[order] = 1:length(values)
    for v in unique(values)
        tied = values .== v
        if count(tied) > 1
            r[tied] .= mean(r[tied])
        end
    end
    return r
end

"Spearman rho of centred rate ranks `rx` against untied ranks `ry`."
function rho(rx, ry)
    c = ry .- mean(ry)
    d = sqrt(sum(abs2, rx) * sum(abs2, c))
    return d > 0 ? sum(rx .* c) / d : 0.0
end

"Sorted |rho| of the rates against `n` random orderings: the permutation test's chance distribution."
function null_magnitudes(rates, n, rng)
    rx = ranks(rates); rx .-= mean(rx)
    m = length(rates)
    return sort([abs(rho(rx, Float64.(randperm(rng, m)))) for _ in 1:n])
end

"Two sided p value of `r` against the chance distribution, counting the observed arrangement itself."
function p_value(r, null_sorted)
    at_least = length(null_sorted) - searchsortedfirst(null_sorted, abs(r) - 1e-12) + 1
    return (at_least + 1) / (length(null_sorted) + 1)
end

"Share of simulated series in which the test finds the link at `alpha` (analysis.power)."
function power(rates, slope, scatter; draws=4000, alpha=0.05, rng, null_sorted)
    rx = ranks(rates); rx .-= mean(rx)
    log_rate = log10.(rates)
    found = 0
    for _ in 1:draws
        log_size = slope .* log_rate .+ scatter .* randn(rng, length(rates))
        ry = Float64.(invperm(sortperm(log_size)))  # ranks of untied sizes
        found += p_value(rho(rx, ry), null_sorted) <= alpha
    end
    return found / draws
end

# ---------------------------------------------------------------- run
function main(args)
    as_json = "--json" in args
    option(name, default) = (i = findfirst(==(name), args); i === nothing ? default : parse(Int, args[i + 1]))
    draws, seed = option("--draws", 8000), option("--seed", 1)
    rng = Xoshiro(seed)

    rates = design(16, 0.5, 5, 4)
    null_sorted = null_magnitudes(rates, 20_000, rng)
    out = Dict{String,Float64}(
        "furnace_days" => furnace_days(rates, 300),
        "design_floor" => Float64(smallest_p(rates)),
    )
    for (i, r) in enumerate(sort(unique(rates)))
        out["rate_$i"] = r
    end
    # Notebook 05: effect b = -0.5 (growth limited by diffusion) at three scatters.
    for scatter in (0.2, 0.35, 0.42)
        out[@sprintf("power_b-0.5_s%.2f", scatter)] =
            power(rates, -0.5, scatter; draws, rng, null_sorted)
    end
    # Notebook 06: b = -a/3 when the number of crystals grows as rate^a.
    for a in (0.5, 1.0, 2.0, 3.0), scatter in (0.2, 0.35)
        out[@sprintf("power_a%.1f_s%.2f", a, scatter)] =
            power(rates, exponent_from_nucleation(a), scatter; draws, rng, null_sorted)
    end

    if as_json
        items = [@sprintf("\"%s\": %.17g", k, out[k]) for k in sort(collect(keys(out)))]
        println("{", join(items, ", "), "}")
    else
        @printf("rates (degC/h): %s\n", join([@sprintf("%.2f", r) for r in sort(unique(rates))], ", "))
        @printf("furnace time of the slow steps: %.0f furnace days; smallest possible p: %.2e\n",
                out["furnace_days"], out["design_floor"])
        @printf("power for b = -0.5: %.2f, %.2f, %.2f at scatter 0.2, 0.35, 0.42 decades (%d series each)\n",
                out["power_b-0.5_s0.20"], out["power_b-0.5_s0.35"], out["power_b-0.5_s0.42"], draws)
        for a in (0.5, 1.0, 2.0, 3.0)
            @printf("a = %.1f (b = %+.3f): power %.2f at scatter 0.2, %.2f at 0.35\n", a,
                    exponent_from_nucleation(a), out[@sprintf("power_a%.1f_s0.20", a)],
                    out[@sprintf("power_a%.1f_s0.35", a)])
        end
    end
end

main(ARGS)
