"""Version 2 Algorithm: Independent Branch and Bound Graph-Coloring Optimization Solver."""

import heapq
import time
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Iterable, List, Optional, Set, Tuple

from graph_utils import COLORS, NUM_COLORS, normalize_adj, validate_adjacency_graph


@dataclass
class BranchBoundState:
    """Explicit state node in the Branch and Bound color-minimization search tree."""

    assignments: Dict[int, int]
    used_colors: FrozenSet[int]
    num_colors_used: int
    uncolored: FrozenSet[int]
    lower_bound: int
    depth: int


@dataclass
class BranchBoundStats:
    """Measured execution metrics for the Branch and Bound optimization solver."""

    expanded_states: int = 0
    generated_states: int = 0
    search_nodes: int = 0
    pruned_states: int = 0
    pruned_by_bound: int = 0
    pruned_by_constraint: int = 0
    incumbent_improvements: int = 0
    initial_incumbent_colors: Optional[int] = None
    best_num_colors: int = 0
    clique_lower_bound: int = 0
    execution_time: float = 0.0
    solved: bool = False
    optimality_proven: bool = False
    budget_reached: bool = False
    status_message: str = "Not run"


class BranchAndBoundColorSolver:
    """
    Version 2 Solver (Independent Branch and Bound Optimization):

    Formulates map coloring as a combinatorial optimization problem:
        Minimize:   number of distinct colors used
        Subject to: every region gets one color in {0..max_colors-1},
                    adjacent regions never share a color,
                    fixed pre-colored clues remain unchanged.

    Key algorithmic components:
      - Explicit BranchBoundState representation with cost & lower bound
      - Saturation-degree (DSATUR) variable selection with degree tie-breaking
      - Color symmetry breaking across unused colors
      - Admissible lower bounds combining used colors, graph clique size, and saturation lookahead
      - Best-first / bound-guided exploration with bound and constraint pruning
      - Honest optimality certification (distinguishing proven optimum vs budget-limited feasible)
    """

    COLORS = list(COLORS)

    def __init__(
        self,
        adj: Dict[int, Iterable[int]],
        clues: Optional[Dict[int, int]] = None,
        max_colors: int = NUM_COLORS,
        time_budget: Optional[float] = 5.0,
        node_limit: Optional[int] = 15000,
    ):
        validation = validate_adjacency_graph(adj)
        if not validation.is_valid:
            raise ValueError(f"Invalid adjacency graph: {'; '.join(validation.errors)}")
        if max_colors < 1 or max_colors > NUM_COLORS:
            raise ValueError(f"max_colors must be between 1 and {NUM_COLORS}, got {max_colors}.")

        self.adj: Dict[int, Set[int]] = normalize_adj(adj)
        self.max_colors = max_colors
        self.clues: Dict[int, int] = dict(clues) if clues else {}
        self.time_budget = time_budget
        self.node_limit = node_limit

        self.best_assignment: Dict[int, int] = {}
        self.assignment: Dict[int, int] = {}
        self.stats = BranchBoundStats()

    def find_clique_lower_bound(self) -> List[int]:
        """
        Compute a valid clique C in G using Bron-Kerbosch with pivoting (bounded work).

        Any clique of size k proves that at least k distinct colors are required,
        providing a mathematically sound lower bound that never overestimates chi(G).
        """
        vertices = sorted(self.adj.keys())
        if not vertices:
            return []

        best_clique: List[int] = [vertices[0]]
        call_count = 0
        max_calls = 4000

        def _bron_kerbosch(r: Set[int], p: Set[int], x: Set[int]) -> None:
            nonlocal best_clique, call_count
            call_count += 1
            if call_count > max_calls:
                return
            if len(r) + len(p) <= len(best_clique):
                return
            if not p and not x:
                if len(r) > len(best_clique):
                    best_clique = sorted(r)
                return

            # Pivot selection maximizing neighbors in P to prune Bron-Kerbosch rapidly
            union_px = p | x
            pivot = max(union_px, key=lambda v: len(self.adj[v] & p))
            candidates = sorted(p - self.adj[pivot], key=lambda v: -len(self.adj[v]))

            for v in candidates:
                nbrs = self.adj[v]
                _bron_kerbosch(r | {v}, p & nbrs, x & nbrs)
                p = p - {v}
                x = x | {v}
                if call_count > max_calls:
                    return

        _bron_kerbosch(set(), set(vertices), set())
        return best_clique

    def _greedy_dsatur_incumbent(self, clues: Dict[int, int]) -> Optional[Dict[int, int]]:
        """
        Construct an initial feasible upper bound (incumbent) via DSATUR greedy coloring.

        Returns a valid coloring using <= max_colors, or None if greedy exceeds max_colors.
        """
        assignments = dict(clues)
        uncolored = set(self.adj.keys()) - set(clues.keys())

        while uncolored:
            # Choose highest saturation degree (distinct neighbor colors), tie-break by degree
            chosen = max(
                uncolored,
                key=lambda r: (
                    len({assignments[nbr] for nbr in self.adj[r] if nbr in assignments}),
                    len(self.adj[r]),
                    -r,
                ),
            )
            nbr_colors = {assignments[nbr] for nbr in self.adj[chosen] if nbr in assignments}
            legal = [c for c in range(self.max_colors) if c not in nbr_colors]
            if not legal:
                return None
            # Prefer already-used colors first to minimize distinct colors
            used = set(assignments.values())
            used_legal = [c for c in legal if c in used]
            assignments[chosen] = used_legal[0] if used_legal else legal[0]
            uncolored.remove(chosen)

        return assignments

    def _validate_clues(self, clues: Dict[int, int]) -> Optional[str]:
        """Validate pre-colored clues; return error string or None if valid."""
        for region, color in clues.items():
            if region not in self.adj:
                return f"Invalid clue region {region}."
            if not isinstance(color, int) or isinstance(color, bool) or not (0 <= color < self.max_colors):
                return f"Invalid clue color {color!r} on region {region}."
            for nbr in self.adj[region]:
                if nbr in clues and clues[nbr] == color:
                    return f"Fixed clue conflict between adjacent regions {region} and {nbr}."
        return None

    def _compute_lower_bound(
        self,
        assignments: Dict[int, int],
        used_colors: FrozenSet[int],
        uncolored: FrozenSet[int],
        clique_lb: int,
    ) -> Tuple[int, bool, Dict[int, Set[int]]]:
        """
        Compute an admissible lower bound and per-region neighbor-color sets.

        Returns (lower_bound, constraint_feasible, nbr_colors_map).
        Never overestimates the true minimum number of distinct colors required.
        """
        num_used = len(used_colors)
        nbr_colors_map: Dict[int, Set[int]] = {}
        saturated_with_all_used: List[int] = []

        for region in uncolored:
            sat = {assignments[nbr] for nbr in self.adj[region] if nbr in assignments}
            nbr_colors_map[region] = sat
            if len(sat) >= self.max_colors:
                # No legal color in 0..max_colors-1 remains for this region
                return self.max_colors + 1, False, nbr_colors_map
            if num_used > 0 and used_colors.issubset(sat):
                saturated_with_all_used.append(region)

        local_lb = num_used
        if saturated_with_all_used:
            # At least one uncolored region cannot reuse any currently used color
            local_lb = num_used + 1
            # If two adjacent uncolored regions both cannot use any current color,
            # they need two distinct new colors
            sat_set = set(saturated_with_all_used)
            for u in saturated_with_all_used:
                if self.adj[u] & sat_set:
                    local_lb = num_used + 2
                    break

        lb = max(num_used, clique_lb, local_lb)
        if lb > self.max_colors:
            return lb, False, nbr_colors_map
        return lb, True, nbr_colors_map

    def solve(
        self,
        clues: Optional[Dict[int, int]] = None,
        time_budget: Optional[float] = None,
        node_limit: Optional[int] = None,
    ) -> bool:
        """
        Run Branch and Bound to find a minimum-color valid coloring up to `max_colors`.

        Returns True if at least one valid coloring within `max_colors` was found.
        """
        start = time.perf_counter()
        eff_time_budget = self.time_budget if time_budget is None else time_budget
        eff_node_limit = self.node_limit if node_limit is None else node_limit
        deadline = (start + eff_time_budget) if eff_time_budget is not None else None

        active_clues = dict(clues) if clues is not None else dict(self.clues)
        self.clues = dict(active_clues)
        self.best_assignment = {}
        self.assignment = {}
        self.stats = BranchBoundStats()

        # Handle empty graph edge case
        if not self.adj:
            self.stats.execution_time = time.perf_counter() - start
            self.stats.solved = True
            self.stats.optimality_proven = True
            self.stats.status_message = "Empty graph trivially solved with 0 colors."
            return True

        clue_error = self._validate_clues(active_clues)
        if clue_error is not None:
            self.stats.pruned_states = 1
            self.stats.pruned_by_constraint = 1
            self.stats.optimality_proven = True
            self.stats.solved = False
            self.stats.execution_time = time.perf_counter() - start
            self.stats.status_message = clue_error
            return False

        # Compute clique lower bound
        clique = self.find_clique_lower_bound()
        clique_lb = len(clique)
        self.stats.clique_lower_bound = clique_lb

        if clique_lb > self.max_colors:
            self.stats.pruned_states = 1
            self.stats.pruned_by_constraint = 1
            self.stats.optimality_proven = True
            self.stats.solved = False
            self.stats.execution_time = time.perf_counter() - start
            self.stats.status_message = (
                f"Infeasible: graph contains a clique of size {clique_lb} (> {self.max_colors} colors)."
            )
            return False

        # Initial incumbent via DSATUR greedy heuristic
        best_num_colors = self.max_colors + 1
        greedy_sol = self._greedy_dsatur_incumbent(active_clues)
        if greedy_sol is not None:
            greedy_k = len(set(greedy_sol.values()))
            if greedy_k <= self.max_colors:
                self.best_assignment = greedy_sol
                self.assignment = dict(greedy_sol)
                best_num_colors = greedy_k
                self.stats.initial_incumbent_colors = greedy_k
                self.stats.best_num_colors = greedy_k
                self.stats.incumbent_improvements = 1

        root_used = frozenset(active_clues.values())
        root_uncolored = frozenset(set(self.adj.keys()) - set(active_clues.keys()))
        root_lb, root_feasible, _ = self._compute_lower_bound(
            active_clues, root_used, root_uncolored, clique_lb
        )

        root_state = BranchBoundState(
            assignments=dict(active_clues),
            used_colors=root_used,
            num_colors_used=len(root_used),
            uncolored=root_uncolored,
            lower_bound=root_lb,
            depth=len(active_clues),
        )

        if not root_feasible:
            self.stats.generated_states = 1
            self.stats.pruned_states = 1
            self.stats.pruned_by_constraint = 1
            self.stats.optimality_proven = True
            self.stats.solved = False
            self.stats.execution_time = time.perf_counter() - start
            self.stats.status_message = "Infeasible: initial constraints allow no valid coloring."
            return False

        # Min-heap priority queue: lowest lower bound first, then fewest colors used, then deepest state
        seq_id = 0
        pq: List[Tuple[int, int, int, int, BranchBoundState]] = []
        heapq.heappush(pq, (root_state.lower_bound, root_state.num_colors_used, -root_state.depth, seq_id, root_state))
        self.stats.generated_states = 1

        budget_reached = False

        while pq:
            # Since pq is a min-heap keyed on lower_bound, if the smallest remaining
            # lower bound cannot beat the incumbent, all remaining states are pruned.
            if pq[0][0] >= best_num_colors:
                remaining = len(pq)
                self.stats.pruned_states += remaining
                self.stats.pruned_by_bound += remaining
                pq.clear()
                break
            if eff_node_limit is not None and self.stats.expanded_states >= eff_node_limit:
                budget_reached = True
                break
            if deadline is not None and time.perf_counter() >= deadline:
                budget_reached = True
                break

            _, _, _, _, state = heapq.heappop(pq)

            # Bound pruning: cannot improve current incumbent
            if state.lower_bound >= best_num_colors:
                self.stats.pruned_states += 1
                self.stats.pruned_by_bound += 1
                continue

            if not state.uncolored:
                # Complete valid assignment strictly improving incumbent
                if state.num_colors_used < best_num_colors and state.num_colors_used <= self.max_colors:
                    best_num_colors = state.num_colors_used
                    self.best_assignment = dict(state.assignments)
                    self.assignment = dict(state.assignments)
                    self.stats.best_num_colors = best_num_colors
                    self.stats.incumbent_improvements += 1
                continue

            self.stats.expanded_states += 1
            self.stats.search_nodes += 1

            # Recompute neighbor colors and check constraint feasibility
            _, feasible, nbr_colors_map = self._compute_lower_bound(
                state.assignments, state.used_colors, state.uncolored, clique_lb
            )
            if not feasible:
                self.stats.pruned_states += 1
                self.stats.pruned_by_constraint += 1
                continue

            # Select next region via DSATUR (highest saturation degree, tie-break highest degree)
            chosen_region = max(
                state.uncolored,
                key=lambda r: (len(nbr_colors_map[r]), len(self.adj[r]), -r),
            )
            blocked_colors = nbr_colors_map[chosen_region]

            # Color symmetry breaking:
            # All colors not yet appearing in `state.used_colors` are interchangeable,
            # so only the smallest unused color needs to be branched on.
            existing_legal = sorted(c for c in state.used_colors if c not in blocked_colors)
            unused_colors = sorted(c for c in range(self.max_colors) if c not in state.used_colors)
            candidate_colors = list(existing_legal)
            if unused_colors:
                candidate_colors.append(unused_colors[0])

            if not candidate_colors:
                self.stats.pruned_states += 1
                self.stats.pruned_by_constraint += 1
                continue

            next_uncolored = state.uncolored - {chosen_region}

            for color in candidate_colors:
                self.stats.generated_states += 1
                next_used = state.used_colors | {color}
                next_num_colors = len(next_used)

                if next_num_colors > self.max_colors:
                    self.stats.pruned_states += 1
                    self.stats.pruned_by_constraint += 1
                    continue

                if next_num_colors >= best_num_colors:
                    self.stats.pruned_states += 1
                    self.stats.pruned_by_bound += 1
                    continue

                next_assignments = dict(state.assignments)
                next_assignments[chosen_region] = color

                child_lb, child_feasible, _ = self._compute_lower_bound(
                    next_assignments, next_used, next_uncolored, clique_lb
                )

                if not child_feasible:
                    self.stats.pruned_states += 1
                    self.stats.pruned_by_constraint += 1
                    continue

                if child_lb >= best_num_colors:
                    self.stats.pruned_states += 1
                    self.stats.pruned_by_bound += 1
                    continue

                seq_id += 1
                child_state = BranchBoundState(
                    assignments=next_assignments,
                    used_colors=next_used,
                    num_colors_used=next_num_colors,
                    uncolored=next_uncolored,
                    lower_bound=child_lb,
                    depth=state.depth + 1,
                )
                heapq.heappush(
                    pq,
                    (child_state.lower_bound, child_state.num_colors_used, -child_state.depth, seq_id, child_state),
                )

        # Drain any remaining heap states whose lower_bound >= best_num_colors to verify true optimality
        if budget_reached:
            optimality_proven = all(item[0] >= best_num_colors for item in pq)
        else:
            optimality_proven = True

        self.stats.budget_reached = budget_reached and not optimality_proven
        self.stats.optimality_proven = optimality_proven
        self.stats.execution_time = time.perf_counter() - start
        self.stats.solved = len(self.best_assignment) == len(self.adj)

        if self.stats.solved:
            self.stats.best_num_colors = len(set(self.best_assignment.values()))
            if self.stats.optimality_proven:
                self.stats.status_message = (
                    f"Optimal coloring proven with {self.stats.best_num_colors} colors "
                    f"(clique LB={clique_lb}) in {self.stats.execution_time * 1000:.2f} ms."
                )
            else:
                self.stats.status_message = (
                    f"Feasible coloring found with {self.stats.best_num_colors} colors "
                    f"(search budget reached; optimality not proven)."
                )
        else:
            self.best_assignment = {}
            self.assignment = {}
            self.stats.best_num_colors = 0
            if self.stats.optimality_proven:
                self.stats.status_message = (
                    f"Proven infeasible within {self.max_colors} colors."
                )
            else:
                self.stats.status_message = (
                    f"No coloring found within {self.max_colors} colors before search budget limit."
                )

        return self.stats.solved
