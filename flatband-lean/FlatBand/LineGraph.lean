/-
Why a line graph has a flat band at eigenvalue −2.

For a finite simple graph `G` with vertices `V` and edges `E`, let `B` be the
`V × E` incidence matrix. This file proves

  1. `Bᵀ B = 2 • 1 + A`, where `A` is the adjacency matrix of the line graph of `G`;
  2. `A + 2` is positive semidefinite, so no eigenvalue of `A` lies below −2;
  3. `|E| ≤ dim (eigenspace of A at −2) + |V|`, so the eigenvalue −2 occurs at
     least `|E| − |V|` times;
  4. for a graph in which every vertex has three neighbours,
     `|V| ≤ 2 · dim (eigenspace of A at −2)`.

The kagome lattice is the line graph of the honeycomb lattice, which has three
neighbours per vertex and two vertices per unit cell, so item 4 gives one state
at −2 per unit cell: a whole band without dispersion.
-/
import Mathlib.Combinatorics.SimpleGraph.LineGraph
import Mathlib.Combinatorics.SimpleGraph.AdjMatrix
import Mathlib.Combinatorics.SimpleGraph.DegreeSum
import Mathlib.LinearAlgebra.Matrix.PosDef
import Mathlib.Algebra.Order.Star.Real
import Mathlib.LinearAlgebra.Matrix.Rank
import Mathlib.LinearAlgebra.Eigenspace.Basic

open Matrix Finset

namespace FlatBand

variable {V : Type*} [Fintype V] [DecidableEq V] (G : SimpleGraph V)

/-! ### The incidence matrix and the line graph -/

/-- The incidence matrix `B`: one row for each vertex, one column for each edge, with entry 1
when the vertex is an end of the edge and 0 otherwise. -/
def edgeInc : Matrix V G.edgeSet ℝ :=
  Matrix.of fun v e => if v ∈ (e : Sym2 V) then 1 else 0

/-- Whether two edges are neighbours in the line graph can be decided by checking every vertex.
Lean needs this to build the adjacency matrix of the line graph. -/
instance : DecidableRel G.lineGraph.Adj := fun _ _ =>
  decidable_of_iff _ SimpleGraph.lineGraph_adj_iff_exists.symm

/-- The matrix whose flat band we are after: the adjacency matrix of the line graph of `G`. -/
abbrev lineAdj : Matrix G.edgeSet G.edgeSet ℝ := G.lineGraph.adjMatrix ℝ

/-! ### Counting shared vertices -/

/-- The `(e, f)` entry of `Bᵀ B` counts the vertices that edges `e` and `f` have in common. -/
theorem transpose_mul_self_apply (e f : G.edgeSet) :
    ((edgeInc G)ᵀ * edgeInc G) e f =
      (#{v | v ∈ (e : Sym2 V) ∧ v ∈ (f : Sym2 V)} : ℝ) := by
  simp only [Matrix.mul_apply, transpose_apply, edgeInc, of_apply, ite_zero_mul_ite_zero,
    mul_one, sum_boole]

/-- An edge has exactly two ends. This is the diagonal of `Bᵀ B`. -/
theorem card_ends (e : G.edgeSet) : #{v | v ∈ (e : Sym2 V)} = 2 := by
  obtain ⟨e, he⟩ := e
  induction e using Sym2.ind with
  | _ a b =>
    -- the two ends are different, because a simple graph has no loops
    have hab : a ≠ b := G.ne_of_adj he
    have hset : ({v | v ∈ s(a, b)} : Finset V) = {a, b} := by
      ext v
      simp
    rw [hset, card_pair hab]

/-- Two different edges share at most one vertex, because two vertices determine an edge. -/
theorem card_shared_le_one {e f : G.edgeSet} (h : e ≠ f) :
    #{v | v ∈ (e : Sym2 V) ∧ v ∈ (f : Sym2 V)} ≤ 1 := by
  rw [card_le_one]
  intro a ha b hb
  simp only [mem_filter, mem_univ, true_and] at ha hb
  by_contra hab
  exact h (Subtype.ext (Sym2.eq_of_ne_mem hab ha.1 hb.1 ha.2 hb.2))

/-! ### The identity `Bᵀ B = 2 + A` -/

/-- **The identity behind the flat band.** `Bᵀ B` is twice the identity plus the adjacency
matrix of the line graph. -/
theorem transpose_mul_self :
    (edgeInc G)ᵀ * edgeInc G = (2 : ℝ) • (1 : Matrix G.edgeSet G.edgeSet ℝ) + lineAdj G := by
  ext e f
  rw [transpose_mul_self_apply]
  by_cases h : e = f
  · -- diagonal: an edge has two ends, and no edge is its own neighbour
    subst h
    simp [card_ends]
  · -- off the diagonal: the two edges share one vertex or none
    have hle := card_shared_le_one G h
    by_cases hs : ∃ v, v ∈ (e : Sym2 V) ∧ v ∈ (f : Sym2 V)
    · have hadj : G.lineGraph.Adj e f := SimpleGraph.lineGraph_adj_iff_exists.mpr ⟨h, hs⟩
      have hpos : 0 < #{v | v ∈ (e : Sym2 V) ∧ v ∈ (f : Sym2 V)} := by
        obtain ⟨v, hv⟩ := hs
        exact card_pos.mpr ⟨v, by simpa using hv⟩
      have hone : #{v | v ∈ (e : Sym2 V) ∧ v ∈ (f : Sym2 V)} = 1 := by omega
      simp [hone, h, hadj]
    · have hadj : ¬ G.lineGraph.Adj e f := fun hadj =>
        hs (SimpleGraph.lineGraph_adj_iff_exists.mp hadj).2
      have hzero : #{v | v ∈ (e : Sym2 V) ∧ v ∈ (f : Sym2 V)} = 0 := by
        rw [card_eq_zero, filter_eq_empty_iff]
        intro v _ hv
        exact hs ⟨v, hv⟩
      simp [hzero, h, hadj]

/-! ### No eigenvalue below −2 -/

/-- `A + 2` is positive semidefinite, because it equals `Bᵀ B`. -/
theorem lineAdj_add_two_posSemidef :
    ((2 : ℝ) • (1 : Matrix G.edgeSet G.edgeSet ℝ) + lineAdj G).PosSemidef := by
  rw [← transpose_mul_self, ← conjTranspose_eq_transpose_of_trivial]
  exact posSemidef_conjTranspose_mul_self _

-- From here on the edges must form a finite type that Lean can enumerate, which needs a
-- procedure deciding whether two vertices are joined.
variable [DecidableRel G.Adj]

/-- Every eigenvalue of the line graph is at least −2. For the hopping Hamiltonian `H = −t A`
with `t > 0` this says that no state lies above the energy `2t`. -/
theorem neg_two_le_of_eigenvector {x : G.edgeSet → ℝ} {μ : ℝ} (hx : x ≠ 0)
    (h : lineAdj G *ᵥ x = μ • x) : -2 ≤ μ := by
  -- `x · (A + 2) x ≥ 0`, and the left side equals `(μ + 2) (x · x)`
  have hpsd := (lineAdj_add_two_posSemidef G).dotProduct_mulVec_nonneg x
  have hxx : 0 < x ⬝ᵥ x := by
    have h0 : 0 ≤ x ⬝ᵥ x := by simpa using dotProduct_star_self_nonneg x
    have hne : x ⬝ᵥ x ≠ 0 := fun h' => hx (dotProduct_self_eq_zero.mp h')
    exact lt_of_le_of_ne h0 (Ne.symm hne)
  have hval : star x ⬝ᵥ (((2 : ℝ) • (1 : Matrix G.edgeSet G.edgeSet ℝ) + lineAdj G) *ᵥ x)
      = (μ + 2) * (x ⬝ᵥ x) := by
    rw [add_mulVec, h, smul_mulVec, one_mulVec, star_trivial, dotProduct_add, dotProduct_smul,
      dotProduct_smul]
    simp only [smul_eq_mul]
    ring
  rw [hval] at hpsd
  nlinarith [hpsd, hxx]

/-! ### The states at −2 -/

/-- The space of states of the line graph with eigenvalue exactly −2: the flat band. -/
abbrev flatSpace : Submodule ℝ (G.edgeSet → ℝ) :=
  Module.End.eigenspace (Matrix.toLin' (lineAdj G)) (-2)

/-- Any vector that `B` sends to zero is an eigenvector of the line graph with eigenvalue −2. -/
theorem ker_edgeInc_le_flatSpace :
    LinearMap.ker (edgeInc G).mulVecLin ≤ flatSpace G := by
  intro x hx
  have hB : edgeInc G *ᵥ x = 0 := by simpa using hx
  -- `(2 + A) x = Bᵀ (B x) = 0`
  have h2 : ((2 : ℝ) • (1 : Matrix G.edgeSet G.edgeSet ℝ) + lineAdj G) *ᵥ x = 0 := by
    rw [← transpose_mul_self, ← mulVec_mulVec, hB, mulVec_zero]
  rw [add_mulVec, smul_mulVec, one_mulVec] at h2
  rw [Module.End.mem_eigenspace_iff, toLin'_apply]
  have h3 : lineAdj G *ᵥ x = -((2 : ℝ) • x) := eq_neg_of_add_eq_zero_right h2
  rw [h3]
  ext e
  simp

/-- **The counting bound.** The number of edges is at most the dimension of the flat band plus
the number of vertices. So the eigenvalue −2 occurs at least `|E| − |V|` times. (Written with a
sum because subtraction of natural numbers stops at zero.) -/
theorem card_edges_le_finrank_flatSpace_add_card :
    Fintype.card G.edgeSet ≤ Module.finrank ℝ (flatSpace G) + Fintype.card V := by
  -- rank–nullity for `B`: dim (range) + dim (kernel) = number of columns = |E|
  have hrn := (edgeInc G).mulVecLin.finrank_range_add_finrank_ker
  rw [Module.finrank_fintype_fun_eq_card] at hrn
  -- the range lies in a space of dimension |V|
  have hrange : Module.finrank ℝ (LinearMap.range (edgeInc G).mulVecLin) ≤ Fintype.card V := by
    simpa using Submodule.finrank_le (LinearMap.range (edgeInc G).mulVecLin)
  -- the kernel lies in the flat band
  have hker := Submodule.finrank_mono (ker_edgeInc_le_flatSpace G)
  omega

/-- **Three neighbours per vertex.** If every vertex of `G` has exactly three neighbours, the
flat band of its line graph has dimension at least half the number of vertices. The honeycomb
lattice has two vertices per unit cell, so this is one flat state per unit cell. -/
theorem card_le_two_mul_finrank_flatSpace_of_cubic (h : G.IsRegularOfDegree 3) :
    Fintype.card V ≤ 2 * Module.finrank ℝ (flatSpace G) := by
  -- handshake: the degrees add up to twice the number of edges, so 3 |V| = 2 |E|
  have hsum := G.sum_degrees_eq_twice_card_edges
  simp only [h.degree_eq, sum_const, card_univ, smul_eq_mul, SimpleGraph.edgeFinset_card] at hsum
  have hbound := card_edges_le_finrank_flatSpace_add_card G
  omega

/-! ### What the proofs rest on

Each line below asks Lean which axioms a theorem depends on. The answer should list only the
three standard axioms of Lean's logic (`propext`, `Classical.choice`, `Quot.sound`) and nothing
else, in particular no `sorryAx`, which would mean an unfinished proof. -/

#print axioms transpose_mul_self
#print axioms neg_two_le_of_eigenvector
#print axioms card_edges_le_finrank_flatSpace_add_card
#print axioms card_le_two_mul_finrank_flatSpace_of_cubic

end FlatBand
