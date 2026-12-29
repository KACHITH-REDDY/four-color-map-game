# Four-Color Map Puzzle Game

An interactive implementation of the **Four-Color Map Puzzle** (inspired by Simon Tatham's Portable Puzzle Collection). Players must color every region on a generated map using four colors such that no two adjacent regions share the same color, starting from a set of locked clues that guarantee a unique solution.

## Algorithmic Progression (3-Review Roadmap)

To minimize level-generation latency and support large maps (`75+` regions), the underlying puzzle generator and hint engine evolve across three reviews:

* **Review 1 — Backtracking + Branch & Bound (Baseline Engine):**
  * Models the map grid as an adjacency graph $G = (V, E)$.
  * Uses **Minimum Remaining Values (MRV)** branching, forward-checking domain pruning, and upper-bound early exit (`solutions > 1`) during clue removal to guarantee a unique valid solution.
* **Review 2 — Dynamic Programming (State Memoization & Bitmasking):**
  * Replaces set-based color domains with 4-bit bitmasks (`0b1111`) for $O(1)$ constraint checks.
  * Caches already-verified partial board configurations in a DP memoization table to eliminate redundant subproblem checks during clue stripping.
* **Review 3 — Divide & Conquer + Greedy Heuristics:**
  * **Divide & Conquer:** Identifies articulation points (cut-vertices) to split large maps into independent sub-graphs and validate them separately.
  * **Greedy:** Selects the most-constrained regions first during clue stripping and powers an $O(V)$ instant player **Hint** button.

## Game Controls
* **Left-Drag (Colored → Blank):** Fill region with the dragged color.
* **Left-Drag (Outside/Blank → Colored):** Erase region color (locked clues cannot be erased).
* **Right-Drag (Colored → Blank):** Toggle candidate pencil-mark dots.
* **`L` Key:** Toggle region ID labels.
* **`N` Key:** Generate a new puzzle and log generation benchmarks.

## Team Contributions
* **Member 1:** Graph & Map Grid Generator
* **Member 2:** Backtracking, Branch & Bound, DP, and D&C Solver Engine
* **Member 3:** Interactive Game UI & Benchmarking Suite
