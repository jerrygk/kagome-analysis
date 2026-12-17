# Build and run the C and C++ programs. Needs a C11 and a C++17 compiler.
#
#     make          build both programs into build/
#     make check    build, run both, and write the CSV files the figure needs
#     make cuda     build the CUDA program (needs an NVIDIA GPU and the CUDA toolkit)
#     make clean

CC ?= cc
NVCC ?= nvcc
CXX ?= c++
CFLAGS ?= -std=c11 -O2 -Wall -Wextra -pedantic
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -pedantic

all: build/kagome_bands build/kagome_states

build/kagome_bands: c/kagome_bands.c
	@mkdir -p build
	$(CC) $(CFLAGS) $< -o $@ -lm

build/kagome_states: cpp/kagome_states.cpp
	@mkdir -p build
	$(CXX) $(CXXFLAGS) $< -o $@

check: all
	build/kagome_bands path 200 > build/bands_path.csv
	build/kagome_bands grid 6 6 > build/bands_grid_6x6.csv
	build/kagome_states
	build/kagome_states --state build/hexagon_state.csv > /dev/null

cuda: build/kagome_bands_cuda

build/kagome_bands_cuda: cuda/kagome_bands.cu
	@mkdir -p build
	$(NVCC) -O2 -arch=native $< -o $@

clean:
	rm -rf build

.PHONY: all check cuda clean
