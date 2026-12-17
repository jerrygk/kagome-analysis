/*
 * The kagome bands and their density of states on an NVIDIA GPU, with CUDA.
 *
 * The C program (../c/kagome_bands.c) explains the physics: for a Bloch wave with
 * wave vector (k1, k2) the three eigenvalues of the kagome adjacency matrix are
 *
 *     -2,   1 - |f(k)|,   1 + |f(k)|,     f(k) = 1 + exp(i k1) + exp(i k2),
 *
 * and the first, which does not depend on k, is the flat band. This program
 * evaluates the same formula on very fine grids of k, where every k is
 * independent of every other: one GPU thread per wave vector. At each k it also
 * builds the 3 x 3 Bloch matrix A(k) and checks that det(A(k) - lambda I)
 * vanishes at the three values, as the C program does.
 *
 * On an m x n torus the allowed wave vectors are k1 = 2 pi a / m, k2 = 2 pi b / n,
 * which give all 3 m n states. Counting those states in narrow bins of energy
 * gives the density of states. Its shape needs millions of wave vectors to show
 * clearly: a spike at -2 holding a third of all states (the flat band), peaks at 0
 * and 2 where the dispersive bands are flat at the M points (van Hove
 * singularities), and a dip to zero at 1, where the two dispersive bands touch at
 * the K points (Dirac points).
 *
 * The same functions are compiled for the CPU as well (__host__ __device__), and
 * every run repeats the work on the CPU and compares the two, so the GPU result is
 * checked on each run. All arithmetic is in double precision.
 *
 * Usage:
 *     kagome_bands_cuda grid m n             bands at every allowed k, CSV like the C program
 *     kagome_bands_cuda dos m n [bins]       density of states, CSV of bins
 * A summary (sizes, checks, timings) goes to standard error. The exit status is 0
 * only if every check passes.
 *
 * Build:
 *     nvcc -O2 -o build/kagome_bands_cuda cuda/kagome_bands.cu
 */
#include <cuda_runtime.h>

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

#define CHECK(call)                                                                       \
    do {                                                                                  \
        cudaError_t status = (call);                                                      \
        if (status != cudaSuccess) {                                                      \
            std::fprintf(stderr, "CUDA error %s at %s:%d\n", cudaGetErrorString(status), \
                         __FILE__, __LINE__);                                             \
            std::exit(2);                                                                 \
        }                                                                                 \
    } while (0)

constexpr double PI = 3.14159265358979323846;
constexpr double TOLERANCE = 1e-9;        // largest |det(A - lambda I)| accepted
constexpr double AGREEMENT = 1e-12;       // largest GPU - CPU difference accepted in a band
constexpr double DOS_LOW = -2.505;        // the bins are 0.01 wide and centred on -2, 0, 1, 2 and 4
constexpr double DOS_WIDTH = 0.01;
constexpr int DOS_BINS = 701;

// ---------------------------------------------------------------- complex numbers
// A minimal complex type usable on both sides; cuComplex.h would do as well.
struct Complex {
    double re, im;
};
__host__ __device__ inline Complex add(Complex a, Complex b) { return {a.re + b.re, a.im + b.im}; }
__host__ __device__ inline Complex sub(Complex a, Complex b) { return {a.re - b.re, a.im - b.im}; }
__host__ __device__ inline Complex mul(Complex a, Complex b)
{
    return {a.re * b.re - a.im * b.im, a.re * b.im + a.im * b.re};
}
__host__ __device__ inline Complex conjugate(Complex a) { return {a.re, -a.im}; }
__host__ __device__ inline Complex phase(double angle) { return {cos(angle), sin(angle)}; }
__host__ __device__ inline double magnitude(Complex a) { return hypot(a.re, a.im); }

// ---------------------------------------------------------------- the physics
struct Bands {
    double flat, lower, upper;
};

// The three eigenvalues at (k1, k2), from |f(k)|.
__host__ __device__ inline Bands bands_at(double k1, double k2)
{
    double size = magnitude(add(add(Complex{1.0, 0.0}, phase(k1)), phase(k2)));
    return {-2.0, 1.0 - size, 1.0 + size};
}

// |det(A(k) - lambda I)| for each of the three values; the largest of the three.
// A(k) has zero diagonal and A_ab = 1 + conj(p_a) p_b off it, with p = (1, e^{i k1}, e^{i k2}).
__host__ __device__ inline double residual_at(double k1, double k2, Bands bands)
{
    Complex p[3] = {{1.0, 0.0}, phase(k1), phase(k2)};
    double values[3] = {bands.flat, bands.lower, bands.upper};
    double worst = 0.0;
    for (int v = 0; v < 3; v++) {
        Complex m[3][3];
        for (int r = 0; r < 3; r++) {
            for (int c = 0; c < 3; c++) {
                m[r][c] = (r == c) ? Complex{-values[v], 0.0}
                                   : add(Complex{1.0, 0.0}, mul(conjugate(p[r]), p[c]));
            }
        }
        Complex det = sub(add(mul(m[0][0], sub(mul(m[1][1], m[2][2]), mul(m[1][2], m[2][1]))),
                              mul(m[0][2], sub(mul(m[1][0], m[2][1]), mul(m[1][1], m[2][0])))),
                          mul(m[0][1], sub(mul(m[1][0], m[2][2]), mul(m[1][2], m[2][0]))));
        double size = magnitude(det);
        worst = size > worst ? size : worst;
    }
    return worst;
}

__host__ __device__ inline int bin_of(double value)
{
    int bin = static_cast<int>(floor((value - DOS_LOW) / DOS_WIDTH));
    return bin < 0 ? 0 : (bin >= DOS_BINS ? DOS_BINS - 1 : bin);
}

// ---------------------------------------------------------------- GPU kernels
// The largest residual is kept as the bit pattern of a non-negative double. For
// non-negative IEEE doubles the order of the bit patterns, read as unsigned
// integers, is the order of the values, so atomicMax on the pattern gives the
// largest double. CUDA has no atomicMax for doubles itself.
__device__ inline void atomic_max_nonnegative(unsigned long long *target, double value)
{
    atomicMax(target, static_cast<unsigned long long>(__double_as_longlong(value)));
}

// One thread per wave vector (a grid-stride loop covers any m n). Writes the bands.
__global__ void bands_kernel(long long m, long long n, double *flat, double *lower, double *upper,
                             unsigned long long *worst)
{
    double mine = 0.0;
    for (long long index = blockIdx.x * (long long)blockDim.x + threadIdx.x; index < m * n;
         index += (long long)gridDim.x * blockDim.x) {
        double k1 = 2.0 * PI * (index / n) / m, k2 = 2.0 * PI * (index % n) / n;
        Bands bands = bands_at(k1, k2);
        flat[index] = bands.flat;
        lower[index] = bands.lower;
        upper[index] = bands.upper;
        double r = residual_at(k1, k2, bands);
        mine = r > mine ? r : mine;
    }
    atomic_max_nonnegative(worst, mine);
}

// The density of states: each block counts into its own histogram in shared memory,
// which is fast and seldom contended, and adds it to the global one at the end.
__global__ void dos_kernel(long long m, long long n, unsigned long long *histogram, unsigned long long *worst)
{
    __shared__ unsigned int local[DOS_BINS];
    for (int i = threadIdx.x; i < DOS_BINS; i += blockDim.x) local[i] = 0;
    __syncthreads();
    double mine = 0.0;
    for (long long index = blockIdx.x * (long long)blockDim.x + threadIdx.x; index < m * n;
         index += (long long)gridDim.x * blockDim.x) {
        double k1 = 2.0 * PI * (index / n) / m, k2 = 2.0 * PI * (index % n) / n;
        Bands bands = bands_at(k1, k2);
        atomicAdd(&local[bin_of(bands.flat)], 1u);
        atomicAdd(&local[bin_of(bands.lower)], 1u);
        atomicAdd(&local[bin_of(bands.upper)], 1u);
        double r = residual_at(k1, k2, bands);
        mine = r > mine ? r : mine;
    }
    atomic_max_nonnegative(worst, mine);
    __syncthreads();
    for (int i = threadIdx.x; i < DOS_BINS; i += blockDim.x) {
        if (local[i]) atomicAdd(&histogram[i], static_cast<unsigned long long>(local[i]));
    }
}

static double as_double(unsigned long long bits)
{
    double value;
    std::memcpy(&value, &bits, sizeof value);
    return value;
}

static double seconds_since(std::chrono::steady_clock::time_point start)
{
    return std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
}

// ---------------------------------------------------------------- the two modes
static int run_grid(long long m, long long n)
{
    long long count = m * n;
    double *flat, *lower, *upper;
    unsigned long long *worst;
    CHECK(cudaMalloc(&flat, count * sizeof(double)));
    CHECK(cudaMalloc(&lower, count * sizeof(double)));
    CHECK(cudaMalloc(&upper, count * sizeof(double)));
    CHECK(cudaMalloc(&worst, sizeof(unsigned long long)));
    CHECK(cudaMemset(worst, 0, sizeof(unsigned long long)));
    bands_kernel<<<256, 256>>>(m, n, flat, lower, upper, worst);
    CHECK(cudaGetLastError());
    std::vector<double> f(count), l(count), u(count);
    unsigned long long worst_bits;
    CHECK(cudaMemcpy(f.data(), flat, count * sizeof(double), cudaMemcpyDeviceToHost));
    CHECK(cudaMemcpy(l.data(), lower, count * sizeof(double), cudaMemcpyDeviceToHost));
    CHECK(cudaMemcpy(u.data(), upper, count * sizeof(double), cudaMemcpyDeviceToHost));
    CHECK(cudaMemcpy(&worst_bits, worst, sizeof worst_bits, cudaMemcpyDeviceToHost));

    double difference = 0.0;
    std::printf("a,b,k1,k2,flat,lower,upper\n");
    for (long long index = 0; index < count; index++) {
        long long a = index / n, b = index % n;
        double k1 = 2.0 * PI * a / m, k2 = 2.0 * PI * b / n;
        Bands cpu = bands_at(k1, k2);
        difference = std::fmax(difference, std::fabs(cpu.flat - f[index]));
        difference = std::fmax(difference, std::fabs(cpu.lower - l[index]));
        difference = std::fmax(difference, std::fabs(cpu.upper - u[index]));
        std::printf("%lld,%lld,%.12f,%.12f,%.12f,%.12f,%.12f\n", a, b, k1, k2, f[index], l[index], u[index]);
    }
    double residual = as_double(worst_bits);
    std::fprintf(stderr, "largest |det(A - lambda I)| on the GPU: %.3e\n", residual);
    std::fprintf(stderr, "largest difference between GPU and CPU bands: %.3e\n", difference);
    CHECK(cudaFree(flat));
    CHECK(cudaFree(lower));
    CHECK(cudaFree(upper));
    CHECK(cudaFree(worst));
    return (residual < TOLERANCE && difference < AGREEMENT) ? EXIT_SUCCESS : EXIT_FAILURE;
}

static int run_dos(long long m, long long n)
{
    unsigned long long *histogram, *worst;
    CHECK(cudaMalloc(&histogram, DOS_BINS * sizeof(unsigned long long)));
    CHECK(cudaMalloc(&worst, sizeof(unsigned long long)));
    CHECK(cudaMemset(histogram, 0, DOS_BINS * sizeof(unsigned long long)));
    CHECK(cudaMemset(worst, 0, sizeof(unsigned long long)));

    cudaEvent_t start, stop;
    CHECK(cudaEventCreate(&start));
    CHECK(cudaEventCreate(&stop));
    int device;
    cudaDeviceProp properties;
    CHECK(cudaGetDevice(&device));
    CHECK(cudaGetDeviceProperties(&properties, device));
    CHECK(cudaEventRecord(start));
    dos_kernel<<<properties.multiProcessorCount * 8, 256>>>(m, n, histogram, worst);
    CHECK(cudaGetLastError());
    CHECK(cudaEventRecord(stop));
    CHECK(cudaEventSynchronize(stop));
    float gpu_ms;
    CHECK(cudaEventElapsedTime(&gpu_ms, start, stop));

    std::vector<unsigned long long> gpu(DOS_BINS);
    unsigned long long worst_bits;
    CHECK(cudaMemcpy(gpu.data(), histogram, DOS_BINS * sizeof(unsigned long long), cudaMemcpyDeviceToHost));
    CHECK(cudaMemcpy(&worst_bits, worst, sizeof worst_bits, cudaMemcpyDeviceToHost));

    // The same count on one CPU core, as the check and as the comparison of speed.
    auto cpu_start = std::chrono::steady_clock::now();
    std::vector<unsigned long long> cpu(DOS_BINS, 0);
    double cpu_worst = 0.0;
    for (long long index = 0; index < m * n; index++) {
        double k1 = 2.0 * PI * (index / n) / m, k2 = 2.0 * PI * (index % n) / n;
        Bands bands = bands_at(k1, k2);
        cpu[bin_of(bands.flat)]++;
        cpu[bin_of(bands.lower)]++;
        cpu[bin_of(bands.upper)]++;
        cpu_worst = std::fmax(cpu_worst, residual_at(k1, k2, bands));
    }
    double cpu_s = seconds_since(cpu_start);

    unsigned long long total = 0, bin_difference = 0;
    for (int i = 0; i < DOS_BINS; i++) {
        total += gpu[i];
        unsigned long long d = gpu[i] > cpu[i] ? gpu[i] - cpu[i] : cpu[i] - gpu[i];
        bin_difference = d > bin_difference ? d : bin_difference;
    }
    std::printf("bin_low,bin_high,count,density\n");
    for (int i = 0; i < DOS_BINS; i++) {
        double low = DOS_LOW + i * DOS_WIDTH;
        // density: states per unit energy per state, so that it integrates to 1
        std::printf("%.3f,%.3f,%llu,%.9f\n", low, low + DOS_WIDTH, gpu[i],
                    gpu[i] / (DOS_WIDTH * 3.0 * m * n));
    }
    double residual = as_double(worst_bits);
    std::fprintf(stderr, "GPU: %s, %lld x %lld wave vectors, %lld states\n", properties.name, m, n, 3 * m * n);
    std::fprintf(stderr, "states counted: %llu; in the bin at -2: %llu (flat band alone: %lld)\n", total,
                 gpu[bin_of(-2.0)], m * n);
    std::fprintf(stderr, "largest |det(A - lambda I)|: GPU %.3e, CPU %.3e\n", residual, cpu_worst);
    std::fprintf(stderr, "largest difference between GPU and CPU bin counts: %llu\n", bin_difference);
    std::fprintf(stderr, "time: GPU kernel %.3f s, one CPU core %.3f s\n", gpu_ms / 1000.0, cpu_s);

    CHECK(cudaFree(histogram));
    CHECK(cudaFree(worst));
    bool ok = total == static_cast<unsigned long long>(3 * m * n) && residual < TOLERANCE &&
              cpu_worst < TOLERANCE && gpu[bin_of(-2.0)] >= static_cast<unsigned long long>(m * n) &&
              bin_difference <= 2;  // a value within rounding of a bin edge may fall either side
    return ok ? EXIT_SUCCESS : EXIT_FAILURE;
}

int main(int argc, char **argv)
{
    if (argc == 4 && std::strcmp(argv[1], "grid") == 0) {
        long long m = std::atoll(argv[2]), n = std::atoll(argv[3]);
        if (m >= 1 && n >= 1 && m * n <= 4'000'000) return run_grid(m, n);
    }
    if ((argc == 4 || argc == 5) && std::strcmp(argv[1], "dos") == 0) {
        long long m = std::atoll(argv[2]), n = std::atoll(argv[3]);
        if (argc == 5 && std::atoi(argv[4]) != DOS_BINS) {
            std::fprintf(stderr, "only %d bins of width %.2f are built in\n", DOS_BINS, DOS_WIDTH);
            return EXIT_FAILURE;
        }
        if (m >= 1 && n >= 1) return run_dos(m, n);
    }
    std::fprintf(stderr, "usage: %s grid m n\n       %s dos m n\n", argv[0], argv[0]);
    return EXIT_FAILURE;
}
