// The flat-band states of the kagome lattice, written down one by one.
//
// The Lean proof (../../flatband-lean) shows that the kagome lattice on an m x n torus
// has at least m n states with eigenvalue -2, but it never says what they look like: it
// counts dimensions. This program builds them. Every state has whole-number amplitudes
// (+1, -1 or 0), so every check below is exact, with no rounding.
//
// The states. Walk round a closed loop of the honeycomb lattice that has an even number
// of bonds and give the bonds the amplitudes +1, -1, +1, -1, ... Each site on the loop
// then meets one +1 and one -1, so the incidence matrix B sends the state to zero, and
// by B^T B = 2 I + A the state is an eigenvector of A with eigenvalue -2.
//   * One loop round each hexagon: m n states. An electron in such a state is trapped
//     on six sites, because the amplitudes that would leak out cancel in pairs.
//   * Two loops that wind once round the torus, one in each direction.
//
// What is checked, exactly, for each size:
//   1. A psi = -2 psi for every one of these states, with A built from its definition
//      (two bonds are neighbours when they share a site) and not from the identity.
//   2. How many of the states are independent (the rank of the matrix whose rows they
//      are). The sum of all hexagon states is zero, because every bond lies on two
//      hexagons with opposite signs, so the hexagons give at most m n - 1.
//      The rank is computed modulo a prime. A rank found modulo a prime can only be
//      smaller than the true rank, never larger, so it is a safe lower bound.
//
// Usage:
//     kagome_states                 check a list of sizes
//     kagome_states m n             check one size
//     kagome_states --state file    also write one hexagon state as CSV, for plotting
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <string>
#include <utility>
#include <vector>

namespace {

using State = std::vector<long long>;

// The honeycomb lattice on an m x n torus, and its line graph.
class Torus {
public:
    Torus(int m, int n) : m_(m), n_(n), neighbours_(3 * m * n) {
        // The bonds at each site. Site numbering: A sites first, then B sites.
        std::vector<std::vector<int>> bonds_at(2 * m * n);
        for (int i = 0; i < m; ++i) {
            for (int j = 0; j < n; ++j) {
                // The A site of cell (i, j) is joined to B(i, j), B(i - 1, j), B(i, j - 1).
                const int a = cell(i, j);
                const int b[3] = {m * n + cell(i, j), m * n + cell(i - 1, j), m * n + cell(i, j - 1)};
                for (int kind = 0; kind < 3; ++kind) {
                    bonds_at[a].push_back(bond(kind, i, j));
                    bonds_at[b[kind]].push_back(bond(kind, i, j));
                }
            }
        }
        // Line graph: two different bonds are neighbours when they share a site.
        for (const auto& here : bonds_at) {
            for (int first : here) {
                for (int second : here) {
                    if (first != second) {
                        neighbours_[first].push_back(second);
                    }
                }
            }
        }
    }

    int cells() const { return m_ * n_; }
    int bonds() const { return 3 * m_ * n_; }

    // Bond `kind` (0, 1 or 2) of cell (i, j); the cell indices wrap round the torus.
    int bond(int kind, int i, int j) const { return 3 * cell(i, j) + kind; }

    // The adjacency matrix of the kagome lattice applied to a state.
    State apply(const State& psi) const {
        State result(psi.size(), 0);
        for (int e = 0; e < bonds(); ++e) {
            for (int f : neighbours_[e]) {
                result[e] += psi[f];
            }
        }
        return result;
    }

    // The loop round the hexagon that belongs to cell (i, j), with alternating signs.
    State hexagon(int i, int j) const {
        State psi(bonds(), 0);
        psi[bond(0, i, j)] = +1;          // A(i, j)       to B(i, j)
        psi[bond(1, i + 1, j)] = -1;      // B(i, j)       to A(i + 1, j)
        psi[bond(2, i + 1, j)] = +1;      // A(i + 1, j)   to B(i + 1, j - 1)
        psi[bond(0, i + 1, j - 1)] = -1;  // B(i + 1, j-1) to A(i + 1, j - 1)
        psi[bond(1, i + 1, j - 1)] = +1;  // A(i + 1, j-1) to B(i, j - 1)
        psi[bond(2, i, j)] = -1;          // B(i, j - 1)   back to A(i, j)
        return psi;
    }

    // A zigzag loop that winds once round the torus: along i (kind 1) or along j (kind 2).
    State winding(int kind) const {
        State psi(bonds(), 0);
        const int length = (kind == 1) ? m_ : n_;
        for (int step = 0; step < length; ++step) {
            const int i = (kind == 1) ? step : 0;
            const int j = (kind == 1) ? 0 : step;
            psi[bond(0, i, j)] = +1;
            psi[bond(kind, i + (kind == 1), j + (kind == 2))] = -1;
        }
        return psi;
    }

private:
    int cell(int i, int j) const { return ((i % m_ + m_) % m_) * n_ + ((j % n_ + n_) % n_); }

    int m_;
    int n_;
    std::vector<std::vector<int>> neighbours_;
};

// Is A psi = -2 psi, entry by entry, in whole numbers?
bool is_flat_state(const Torus& lattice, const State& psi) {
    const State image = lattice.apply(psi);
    for (std::size_t e = 0; e < psi.size(); ++e) {
        if (image[e] != -2 * psi[e]) {
            return false;
        }
    }
    return true;
}

constexpr long long kPrime = 1'000'000'007;

long long power_mod(long long base, long long exponent) {
    long long result = 1;
    base %= kPrime;
    while (exponent > 0) {
        if (exponent & 1) {
            result = result * base % kPrime;
        }
        base = base * base % kPrime;
        exponent >>= 1;
    }
    return result;
}

// Rank of the matrix whose rows are the given states, by Gaussian elimination modulo a
// prime. Division becomes multiplication by the inverse, a^(p - 2), by Fermat's theorem.
int rank_mod_prime(std::vector<State> rows) {
    for (auto& row : rows) {
        for (auto& value : row) {
            value = ((value % kPrime) + kPrime) % kPrime;
        }
    }
    int rank = 0;
    const std::size_t columns = rows.empty() ? 0 : rows[0].size();
    for (std::size_t column = 0; column < columns && rank < static_cast<int>(rows.size()); ++column) {
        std::size_t pivot = rank;
        while (pivot < rows.size() && rows[pivot][column] == 0) {
            ++pivot;
        }
        if (pivot == rows.size()) {
            continue;  // no row has an entry in this column
        }
        std::swap(rows[rank], rows[pivot]);
        const long long inverse = power_mod(rows[rank][column], kPrime - 2);
        for (std::size_t other = rank + 1; other < rows.size(); ++other) {
            const long long factor = rows[other][column] * inverse % kPrime;
            if (factor == 0) {
                continue;
            }
            for (std::size_t c = column; c < columns; ++c) {
                rows[other][c] = ((rows[other][c] - factor * rows[rank][c]) % kPrime + kPrime) % kPrime;
            }
        }
        ++rank;
    }
    return rank;
}

// Check one size and print one line of the table. Returns false if a check fails.
bool check(int m, int n) {
    const Torus lattice(m, n);
    std::vector<State> states;
    for (int i = 0; i < m; ++i) {
        for (int j = 0; j < n; ++j) {
            states.push_back(lattice.hexagon(i, j));
        }
    }
    const int rank_hexagons = rank_mod_prime(states);
    states.push_back(lattice.winding(1));
    states.push_back(lattice.winding(2));
    const int rank_all = rank_mod_prime(states);

    bool all_flat = true;
    for (const State& psi : states) {
        all_flat = all_flat && is_flat_state(lattice, psi);
    }
    // The Lean theorem promises at least m n independent states at -2.
    const bool enough = rank_all >= lattice.cells();
    std::cout << std::setw(3) << m << std::setw(4) << n << std::setw(8) << lattice.bonds()
              << std::setw(10) << states.size() << std::setw(10) << (all_flat ? "yes" : "NO")
              << std::setw(10) << rank_hexagons << std::setw(10) << rank_all
              << std::setw(8) << lattice.cells() << (enough ? "" : "   FEWER THAN m n") << '\n';
    return all_flat && enough;
}

// Write the hexagon state of cell (1, 1) on a 4 x 4 patch, with the position of every
// kagome site, so that it can be drawn. A kagome site sits at the middle of a bond.
void write_state(const std::string& path) {
    const int m = 4, n = 4;
    const Torus lattice(m, n);
    const State psi = lattice.hexagon(1, 1);
    // Lattice translations a1 = (1, 0), a2 = (1/2, sqrt(3)/2). The B site of a cell sits
    // at delta = (a1 + a2) / 3 from its A site, which puts the three bonds 120 degrees apart.
    const double a1[2] = {1.0, 0.0};
    const double a2[2] = {0.5, std::sqrt(3.0) / 2.0};
    const double delta[2] = {(a1[0] + a2[0]) / 3.0, (a1[1] + a2[1]) / 3.0};
    // Bond 0 ends at A + delta, bond 1 at A + delta - a1, bond 2 at A + delta - a2.
    const double end[3][2] = {{delta[0], delta[1]},
                              {delta[0] - a1[0], delta[1] - a1[1]},
                              {delta[0] - a2[0], delta[1] - a2[1]}};
    std::ofstream out(path);
    out << "x,y,amplitude\n" << std::setprecision(12);
    for (int i = 0; i < m; ++i) {
        for (int j = 0; j < n; ++j) {
            for (int kind = 0; kind < 3; ++kind) {
                const double x = i * a1[0] + j * a2[0] + end[kind][0] / 2.0;
                const double y = i * a1[1] + j * a2[1] + end[kind][1] / 2.0;
                out << x << ',' << y << ',' << psi[lattice.bond(kind, i, j)] << '\n';
            }
        }
    }
}

}  // namespace

int main(int argc, char** argv) {
    std::vector<std::pair<int, int>> sizes = {{2, 2}, {2, 3}, {3, 3}, {4, 5}, {6, 6}, {12, 12}};
    if (argc == 3 && std::string(argv[1]) == "--state") {
        write_state(argv[2]);
    } else if (argc == 3) {
        sizes = {{std::atoi(argv[1]), std::atoi(argv[2])}};
    } else if (argc != 1) {
        std::cerr << "usage: " << argv[0] << " [m n | --state file]\n";
        return EXIT_FAILURE;
    }
    std::cout << "  m   n   bonds    states  all flat  rank hex  rank all     m n\n";
    bool ok = true;
    for (const auto& [m, n] : sizes) {
        if (m < 2 || n < 2) {
            std::cerr << "both sides must be at least 2\n";
            return EXIT_FAILURE;
        }
        ok = check(m, n) && ok;
    }
    return ok ? EXIT_SUCCESS : EXIT_FAILURE;
}
