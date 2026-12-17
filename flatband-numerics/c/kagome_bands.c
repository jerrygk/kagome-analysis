/*
 * Band structure of the kagome lattice in closed form.
 *
 * The kagome lattice is the line graph of the honeycomb lattice. The honeycomb used
 * here is the one of ../../flatband-lean/FlatBand/Honeycomb.lean: the A site of unit
 * cell (i, j) is joined to the B sites of cells (i, j), (i - 1, j) and (i, j - 1).
 * Each unit cell therefore owns three bonds, and the bonds are the kagome sites.
 *
 * For a Bloch wave, the amplitude in cell (i, j) is exp(i (k1 i + k2 j)) times the
 * amplitude in cell (0, 0). The incidence matrix B (sites by bonds) then becomes a
 * 2 x 3 matrix for each k:
 *
 *     row A:  ( 1,  1,          1          )   A(i, j) ends the three bonds of its cell
 *     row B:  ( 1,  exp(i k1),  exp(i k2)  )   B(i, j) ends bond 0 of (i, j),
 *                                              bond 1 of (i + 1, j), bond 2 of (i, j + 1)
 *
 * The identity proved in Lean, B^T B = 2 I + A, holds for each k with the conjugate
 * transpose: B(k)^dagger B(k) = 2 I + A(k), where A(k) is the 3 x 3 Bloch matrix of
 * the kagome lattice. The non-zero eigenvalues of B^dagger B (3 x 3) are those of
 * B B^dagger (2 x 2), which is ((3, conj f), (f, 3)) with
 *
 *     f(k) = 1 + exp(i k1) + exp(i k2).
 *
 * So B^dagger B has eigenvalues 0, 3 - |f|, 3 + |f|, and the kagome bands are
 *
 *     -2,   1 - |f(k)|,   1 + |f(k)|.
 *
 * The first does not depend on k: that is the flat band. No eigenvalue solver is
 * needed. As a check that the algebra above is right, the program also builds A(k)
 * entry by entry and verifies that det(A(k) - lambda I) vanishes at each of the
 * three values.
 *
 * For the hopping Hamiltonian H = -t A with t > 0 the energies are E = -t lambda,
 * so the flat band sits at E = +2t, the top of the spectrum.
 *
 * Usage:
 *     kagome_bands path [points per segment]   bands along Gamma - K - M - Gamma
 *     kagome_bands grid m n                    bands at the k allowed on an m x n torus
 * Output is CSV on standard output.
 */
#include <complex.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define PI 3.14159265358979323846
#define TOLERANCE 1e-9

typedef struct {
    double flat;  /* always -2 */
    double lower; /* 1 - |f| */
    double upper; /* 1 + |f| */
} Bands;

/* f(k) = 1 + exp(i k1) + exp(i k2): the same function that gives the bands of graphene. */
static double complex structure_factor(double k1, double k2)
{
    return 1.0 + cexp(I * k1) + cexp(I * k2);
}

static Bands bands_at(double k1, double k2)
{
    double size = cabs(structure_factor(k1, k2));
    Bands bands = {-2.0, 1.0 - size, 1.0 + size};
    return bands;
}

/*
 * The Bloch matrix A(k) of the kagome lattice, from B^dagger B = 2 I + A:
 * off the diagonal A_ab = conj(B_Aa) B_Ab + conj(B_Ba) B_Bb = 1 + conj(p_a) p_b
 * with p = (1, exp(i k1), exp(i k2)), and the diagonal is zero.
 */
static void bloch_matrix(double k1, double k2, double complex a[3][3])
{
    double complex p[3] = {1.0, cexp(I * k1), cexp(I * k2)};
    for (int row = 0; row < 3; row++) {
        for (int col = 0; col < 3; col++) {
            a[row][col] = (row == col) ? 0.0 : 1.0 + conj(p[row]) * p[col];
        }
    }
}

/* det(A - lambda I) for a 3 x 3 matrix, by expansion along the first row. */
static double complex shifted_determinant(double complex a[3][3], double lambda)
{
    double complex m[3][3];
    for (int row = 0; row < 3; row++) {
        for (int col = 0; col < 3; col++) {
            m[row][col] = a[row][col] - ((row == col) ? lambda : 0.0);
        }
    }
    return m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
         - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
         + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
}

/* How far the closed-form values are from being eigenvalues of A(k). Zero if exact. */
static double residual_at(double k1, double k2)
{
    double complex a[3][3];
    bloch_matrix(k1, k2, a);
    Bands bands = bands_at(k1, k2);
    double values[3] = {bands.flat, bands.lower, bands.upper};
    double worst = 0.0;
    for (int index = 0; index < 3; index++) {
        double size = cabs(shifted_determinant(a, values[index]));
        if (size > worst) {
            worst = size;
        }
    }
    return worst;
}

/*
 * Length of a step in k-space. k1 and k2 are the components of k along the two
 * lattice translations a1 and a2, which have length 1 and meet at 60 degrees, so
 * |k|^2 = (4/3) (k1^2 - k1 k2 + k2^2).
 */
static double k_length(double dk1, double dk2)
{
    return sqrt(4.0 / 3.0 * (dk1 * dk1 - dk1 * dk2 + dk2 * dk2));
}

/*
 * The high-symmetry points, found from f and not copied from a table:
 *   Gamma: k = 0, where |f| = 3 and the lower dispersive band touches the flat band;
 *   K:     where f = 0, so the two dispersive bands touch (the Dirac point),
 *          1 + exp(i k1) + exp(i k2) = 0 gives k1 = -k2 = 2 pi / 3;
 *   M:     half a reciprocal lattice vector, k = (pi, 0), where |f| = 1.
 */
static int print_path(int points_per_segment)
{
    const char *names[4] = {"Gamma", "K", "M", "Gamma"};
    double corner[4][2] = {{0.0, 0.0}, {2.0 * PI / 3.0, -2.0 * PI / 3.0}, {PI, 0.0}, {0.0, 0.0}};
    double distance = 0.0;
    double worst = 0.0;

    printf("segment,distance,k1,k2,flat,lower,upper\n");
    for (int segment = 0; segment < 3; segment++) {
        double step1 = (corner[segment + 1][0] - corner[segment][0]) / points_per_segment;
        double step2 = (corner[segment + 1][1] - corner[segment][1]) / points_per_segment;
        /* the last point of a segment is the first of the next, so print it once */
        int last = (segment == 2) ? points_per_segment : points_per_segment - 1;
        for (int point = 0; point <= last; point++) {
            double k1 = corner[segment][0] + point * step1;
            double k2 = corner[segment][1] + point * step2;
            Bands bands = bands_at(k1, k2);
            double residual = residual_at(k1, k2);
            if (residual > worst) {
                worst = residual;
            }
            printf("%s-%s,%.12f,%.12f,%.12f,%.12f,%.12f,%.12f\n", names[segment], names[segment + 1],
                   distance + point * k_length(step1, step2), k1, k2, bands.flat, bands.lower, bands.upper);
        }
        distance += points_per_segment * k_length(step1, step2);
    }
    fprintf(stderr, "largest |det(A - lambda I)| on the path: %.3e\n", worst);
    return worst < TOLERANCE ? EXIT_SUCCESS : EXIT_FAILURE;
}

/*
 * On a torus of m x n unit cells a wave must return to itself after m steps along
 * the first direction and n along the second, so k1 = 2 pi a / m and k2 = 2 pi b / n
 * for whole numbers a and b. These m n values of k give all 3 m n states.
 */
static int print_grid(int m, int n)
{
    double worst = 0.0;
    printf("a,b,k1,k2,flat,lower,upper\n");
    for (int a = 0; a < m; a++) {
        for (int b = 0; b < n; b++) {
            double k1 = 2.0 * PI * a / m;
            double k2 = 2.0 * PI * b / n;
            Bands bands = bands_at(k1, k2);
            double residual = residual_at(k1, k2);
            if (residual > worst) {
                worst = residual;
            }
            printf("%d,%d,%.12f,%.12f,%.12f,%.12f,%.12f\n", a, b, k1, k2, bands.flat, bands.lower, bands.upper);
        }
    }
    fprintf(stderr, "largest |det(A - lambda I)| on the grid: %.3e\n", worst);
    return worst < TOLERANCE ? EXIT_SUCCESS : EXIT_FAILURE;
}

int main(int argc, char **argv)
{
    if (argc >= 2 && strcmp(argv[1], "path") == 0) {
        int points = (argc >= 3) ? atoi(argv[2]) : 100;
        if (points >= 1) {
            return print_path(points);
        }
    }
    if (argc == 4 && strcmp(argv[1], "grid") == 0) {
        int m = atoi(argv[2]);
        int n = atoi(argv[3]);
        if (m >= 1 && n >= 1) {
            return print_grid(m, n);
        }
    }
    fprintf(stderr, "usage: %s path [points per segment]\n       %s grid m n\n", argv[0], argv[0]);
    return EXIT_FAILURE;
}
