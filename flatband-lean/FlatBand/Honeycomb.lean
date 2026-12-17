/-
The honeycomb lattice on a torus, and the flat band of the kagome lattice.

The honeycomb lattice has two sites per unit cell, called A and B here. With `m × n` unit
cells and periodic boundaries, the A site of cell `(i, j)` is joined to the B sites of the
cells `(i, j)`, `(i − 1, j)` and `(i, j − 1)`. Both `m` and `n` must be at least 2, because
with a side of length 1 two of those three neighbours would be the same site.

The kagome lattice is taken to be the line graph of this honeycomb lattice: its sites are the
bonds of the honeycomb, and two of them are neighbours when the bonds meet. That is the
definition used here; the file does not build the kagome lattice separately and compare.

Result: the kagome lattice on an `m × n` torus has at least `m * n` independent states at
eigenvalue −2, one for each unit cell.
-/
import FlatBand.LineGraph
import Mathlib.Data.ZMod.Basic

open Finset

namespace FlatBand

variable {m n : ℕ}

/-- A site of the honeycomb lattice: the unit cell `(i, j)`, counted modulo `m` and `n`, and
the sublattice (`false` for A, `true` for B). -/
abbrev HSite (m n : ℕ) := ZMod m × ZMod n × Bool

/-- `link a b` says that the B site in the cell of `b` is one of the three neighbours of the
A site in the cell of `a`. Only the cell coordinates are used. -/
def link (a b : HSite m n) : Prop :=
  (b.1 = a.1 ∧ b.2.1 = a.2.1) ∨ (b.1 = a.1 - 1 ∧ b.2.1 = a.2.1) ∨ (b.1 = a.1 ∧ b.2.1 = a.2.1 - 1)

instance (a b : HSite m n) : Decidable (link a b) := by unfold link; infer_instance

/-- The honeycomb lattice on an `m × n` torus. Every bond joins an A site to a B site. -/
def honeycomb (m n : ℕ) : SimpleGraph (HSite m n) where
  Adj u v := (u.2.2 = false ∧ v.2.2 = true ∧ link u v) ∨ (v.2.2 = false ∧ u.2.2 = true ∧ link v u)
  symm.symm _ _ h := h.symm
  -- no site is its own neighbour, because a bond joins two different sublattices
  loopless.irrefl u h := by rcases h with ⟨h1, h2, _⟩ | ⟨h1, h2, _⟩ <;> simp [h1] at h2

/-- The rule for neighbours, written out. -/
theorem honeycomb_adj (u v : HSite m n) : (honeycomb m n).Adj u v ↔
    (u.2.2 = false ∧ v.2.2 = true ∧ link u v) ∨ (v.2.2 = false ∧ u.2.2 = true ∧ link v u) :=
  Iff.rfl

instance : DecidableRel (honeycomb m n).Adj := fun u v => by
  unfold honeycomb; infer_instance

/-- On a ring of at least two cells, stepping back by one cell changes the cell. -/
theorem sub_one_ne (hm : 1 < m) (i : ZMod m) : i - 1 ≠ i := by
  have : Fact (1 < m) := ⟨hm⟩
  simp [sub_eq_self]

/-- On a ring of at least two cells, stepping forward by one cell changes the cell. -/
theorem add_one_ne (hm : 1 < m) (i : ZMod m) : i + 1 ≠ i := by
  have : Fact (1 < m) := ⟨hm⟩
  simp

variable [NeZero m] [NeZero n]

/-- Every site of the honeycomb lattice has exactly three neighbours. -/
theorem honeycomb_cubic (hm : 1 < m) (hn : 1 < n) : (honeycomb m n).IsRegularOfDegree 3 := by
  have hi := sub_one_ne hm
  have hj := sub_one_ne hn
  have hi' := add_one_ne hm
  have hj' := add_one_ne hn
  rintro ⟨i, j, s⟩
  rw [← SimpleGraph.card_neighborFinset_eq_degree, card_eq_three]
  cases s
  · -- an A site: its neighbours are three B sites
    refine ⟨(i, j, true), (i - 1, j, true), (i, j - 1, true), ?_, ?_, ?_, ?_⟩
    · simp [(hi i).symm]
    · simp [(hj j).symm]
    · simp [hi i]
    · ext ⟨i', j', s'⟩
      simp only [SimpleGraph.mem_neighborFinset, honeycomb_adj, link, mem_insert, mem_singleton,
        Prod.mk.injEq]
      cases s' <;> simp
  · -- a B site: its neighbours are three A sites
    refine ⟨(i, j, false), (i + 1, j, false), (i, j + 1, false), ?_, ?_, ?_, ?_⟩
    · simp [(hi' i).symm]
    · simp [(hj' j).symm]
    · simp [hi' i]
    · ext ⟨i', j', s'⟩
      simp only [SimpleGraph.mem_neighborFinset, honeycomb_adj, link, mem_insert, mem_singleton,
        Prod.mk.injEq, eq_sub_iff_add_eq]
      cases s' <;> simp
      tauto

/-- **The flat band of the kagome lattice.** The line graph of the honeycomb lattice on an
`m × n` torus has at least `m * n` independent states with eigenvalue exactly −2: one state
for each unit cell, which is a whole band without dispersion. -/
theorem kagome_flat_band (hm : 1 < m) (hn : 1 < n) :
    m * n ≤ Module.finrank ℝ (flatSpace (honeycomb m n)) := by
  have h := card_le_two_mul_finrank_flatSpace_of_cubic _ (honeycomb_cubic hm hn)
  have hcard : Fintype.card (HSite m n) = 2 * (m * n) := by
    simp [HSite, ZMod.card]
    ring
  rw [hcard] at h
  omega

#print axioms kagome_flat_band

end FlatBand
