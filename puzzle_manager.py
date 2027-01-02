"""Puzzle generation, clue masking, validation, and fair algorithm comparison."""

import random
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from branch_bound import BranchAndBoundColorSolver, BranchBoundStats
from generator import MapGraphGenerator
from graph_utils import (
    DIFFICULTY_CONFIGS,
    DifficultyConfig,
    compute_graph_metrics,
    is_valid_coloring,
    normalize_adj,
    validate_grid_and_graph,
)
from solver import BacktrackingStats, MapColorSolver

VERSION_BACKTRACKING = "backtracking"
VERSION_BRANCH_AND_BOUND = "branch_bound"

VERSION_NAMES: Dict[str, str] = {
    VERSION_BACKTRACKING: "Backtracking Map Game",
    VERSION_BRANCH_AND_BOUND: "Branch & Bound Map Game",
}


@dataclass
class PuzzleData:
    """Complete verified puzzle instance ready for gameplay."""

    difficulty: str
    algorithm_version: str
    width: int
    height: int
    num_regions: int
    grid: List[List[int]]
    adj: Dict[int, Set[int]]
    centers: Dict[int, Tuple[float, float]]
    region_cells: Dict[int, List[Tuple[int, int]]]
    clues: Dict[int, int]
    reference_solution: Dict[int, int]
    is_unique: bool
    solution_count_checked: int
    graph_metrics: Dict[str, float]
    backtracking_stats: Optional[BacktrackingStats] = None
    branch_bound_stats: Optional[BranchBoundStats] = None
    generation_time: float = 0.0
    clue_note: str = ""


@dataclass
class AlgorithmComparisonResult:
    """Side-by-side results from running both algorithms on the exact same graph."""

    difficulty: str
    width: int
    height: int
    num_regions: int
    num_edges: int
    grid: List[List[int]]
    adj: Dict[int, Set[int]]
    clues: Dict[int, int]
    backtracking_stats: BacktrackingStats
    backtracking_solution: Dict[int, int]
    branch_bound_stats: BranchBoundStats
    branch_bound_solution: Dict[int, int]


class PuzzleManager:
    """Coordinates map generation, solver execution, clue creation, and fair comparison."""

    def get_difficulty_config(self, difficulty: str) -> DifficultyConfig:
        """Return configuration for a difficulty level, raising ValueError if unknown."""
        if difficulty not in DIFFICULTY_CONFIGS:
            raise ValueError(
                f"Unknown difficulty {difficulty!r}. Valid options: {list(DIFFICULTY_CONFIGS.keys())}."
            )
        return DIFFICULTY_CONFIGS[difficulty]

    def _select_initial_clues(
        self,
        adj: Dict[int, Set[int]],
        reference_solution: Dict[int, int],
        target_clues: int,
        rng: random.Random,
    ) -> Tuple[Dict[int, int], bool, int, str]:
        """
        Select valid initial clues from `reference_solution` and verify uniqueness.

        Does NOT use Branch and Bound (which is reserved strictly as the Version 2
        minimum-color graph-coloring solver). Always guarantees at least one valid
        solution (`reference_solution`), and only claims uniqueness when verified.
        """
        n = len(adj)
        if n == 0:
            return {}, True, 1, "Empty graph."

        target_clues = max(1, min(n, target_clues))
        regions = sorted(adj.keys())

        # Prefer high-degree / color-diverse anchor regions so clues spread across colors and the map
        ranked_regions = sorted(
            regions,
            key=lambda r: (-len(adj[r]), rng.random()),
        )

        # Ensure at least one representative of each color present in the reference solution (if budget permits)
        selected: List[int] = []
        seen_colors: Set[int] = set()
        for r in ranked_regions:
            c = reference_solution[r]
            if c not in seen_colors and len(selected) < target_clues:
                selected.append(r)
                seen_colors.add(c)

        for r in ranked_regions:
            if len(selected) >= target_clues:
                break
            if r not in selected:
                selected.append(r)

        clues = {r: reference_solution[r] for r in selected}

        # Verify solution count honestly using the Backtracking counter (limit=2)
        verifier = MapColorSolver(adj)
        sol_count, completed = verifier.count_solutions(clues=clues, limit=2, time_budget=0.4)

        is_unique = completed and sol_count == 1
        if is_unique:
            note = f"{len(clues)} fixed clues verified to yield a unique 4-coloring."
        else:
            note = (
                f"{len(clues)} fixed clues guaranteed solvable "
                "(multiple valid 4-colorings possible)."
            )

        return clues, is_unique, sol_count, note

    def generate_puzzle(
        self,
        difficulty: str = "Medium",
        algorithm_version: str = VERSION_BACKTRACKING,
        seed: Optional[int] = None,
    ) -> PuzzleData:
        """
        Generate a complete, validated puzzle using the requested algorithm version.

        Version 1 (`backtracking`) uses MapColorSolver (MRV + Forward Checking).
        Version 2 (`branch_bound`) uses BranchAndBoundColorSolver (min-color optimization).
        """
        if algorithm_version not in VERSION_NAMES:
            raise ValueError(
                f"Unknown algorithm version {algorithm_version!r}. "
                f"Valid options: {list(VERSION_NAMES.keys())}."
            )

        start = time.perf_counter()
        config = self.get_difficulty_config(difficulty)
        rng = random.Random(seed) if seed is not None else random.Random()

        generator = MapGraphGenerator(
            width=config.width,
            height=config.height,
            num_regions=config.num_regions,
            seed=seed,
        )
        grid, adj = generator.generate()

        validation = validate_grid_and_graph(grid, adj, expected_regions=config.num_regions)
        if not validation.is_valid:
            raise RuntimeError(f"Generated invalid map graph: {'; '.join(validation.errors)}")

        bt_stats: Optional[BacktrackingStats] = None
        bnb_stats: Optional[BranchBoundStats] = None
        reference_solution: Dict[int, int] = {}

        if algorithm_version == VERSION_BACKTRACKING:
            solver = MapColorSolver(
                adj,
                randomize_colors=True,
                seed=seed,
            )
            solved = solver.solve(time_budget=config.search_time_budget)
            if not solved:
                raise RuntimeError(
                    f"Backtracking solver failed to color generated map: {solver.stats.status_message}"
                )
            valid, errors = is_valid_coloring(adj, solver.assignment)
            if not valid:
                raise RuntimeError(f"Backtracking produced invalid coloring: {errors}")
            bt_stats = solver.stats
            reference_solution = dict(solver.assignment)

        else:
            bnb_solver = BranchAndBoundColorSolver(
                adj,
                time_budget=config.search_time_budget,
                node_limit=config.search_node_limit,
            )
            solved = bnb_solver.solve()
            if not solved:
                raise RuntimeError(
                    f"Branch and Bound solver failed to color generated map: {bnb_solver.stats.status_message}"
                )
            valid, errors = is_valid_coloring(adj, bnb_solver.best_assignment)
            if not valid:
                raise RuntimeError(f"Branch and Bound produced invalid coloring: {errors}")
            bnb_stats = bnb_solver.stats
            reference_solution = dict(bnb_solver.best_assignment)

        target_clues = max(1, round(config.num_regions * config.clue_ratio))
        clues, is_unique, sol_count, clue_note = self._select_initial_clues(
            adj=adj,
            reference_solution=reference_solution,
            target_clues=target_clues,
            rng=rng,
        )

        # Verify that the puzzle with fixed clues still admits the reference solution
        valid_clues, clue_errors = is_valid_coloring(adj, clues, partial=True)
        if not valid_clues:
            raise RuntimeError(f"Generated clues failed validation: {clue_errors}")

        return PuzzleData(
            difficulty=difficulty,
            algorithm_version=algorithm_version,
            width=config.width,
            height=config.height,
            num_regions=config.num_regions,
            grid=grid,
            adj=adj,
            centers=dict(generator.centers),
            region_cells={k: list(v) for k, v in generator.region_cells.items()},
            clues=clues,
            reference_solution=reference_solution,
            is_unique=is_unique,
            solution_count_checked=sol_count,
            graph_metrics=compute_graph_metrics(adj),
            backtracking_stats=bt_stats,
            branch_bound_stats=bnb_stats,
            generation_time=time.perf_counter() - start,
            clue_note=clue_note,
        )

    def compare_algorithms(
        self,
        adj: Optional[Dict[int, Set[int]]] = None,
        grid: Optional[List[List[int]]] = None,
        difficulty: str = "Medium",
        clues: Optional[Dict[int, int]] = None,
        seed: Optional[int] = None,
    ) -> AlgorithmComparisonResult:
        """
        Run Backtracking and Branch and Bound independently on the EXACT SAME
        adjacency graph and starting clues for an honest, fair comparison.
        """
        config = self.get_difficulty_config(difficulty)

        if adj is None:
            gen = MapGraphGenerator(
                width=config.width,
                height=config.height,
                num_regions=config.num_regions,
                seed=seed,
            )
            grid, adj = gen.generate()
        else:
            adj = normalize_adj(adj)

        active_clues = dict(clues) if clues else {}
        metrics = compute_graph_metrics(adj)

        # Run Version 1: Backtracking (deterministic color order for fair comparison)
        bt_solver = MapColorSolver(adj, clues=active_clues, randomize_colors=False)
        bt_solver.solve(time_budget=config.search_time_budget)

        # Run Version 2: Branch and Bound on the identical graph & clues
        bnb_solver = BranchAndBoundColorSolver(
            adj,
            clues=active_clues,
            time_budget=config.search_time_budget,
            node_limit=config.search_node_limit,
        )
        bnb_solver.solve()

        return AlgorithmComparisonResult(
            difficulty=difficulty,
            width=len(grid[0]) if grid else config.width,
            height=len(grid) if grid else config.height,
            num_regions=len(adj),
            num_edges=int(metrics["edges"]),
            grid=grid if grid is not None else [],
            adj=adj,
            clues=active_clues,
            backtracking_stats=bt_solver.stats,
            backtracking_solution=dict(bt_solver.assignment),
            branch_bound_stats=bnb_solver.stats,
            branch_bound_solution=dict(bnb_solver.best_assignment),
        )