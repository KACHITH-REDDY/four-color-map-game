"""Shared graph validation utilities, color constants, and difficulty presets."""

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

COLORS: Tuple[str, ...] = ("Red", "Blue", "Green", "Yellow")
NUM_COLORS: int = len(COLORS)
COLOR_TO_INDEX: Dict[str, int] = {name: idx for idx, name in enumerate(COLORS)}


@dataclass(frozen=True)
class DifficultyConfig:
    """Configuration parameters for each gameplay difficulty level."""

    name: str
    width: int
    height: int
    num_regions: int
    clue_ratio: float
    search_time_budget: float
    search_node_limit: int
    description: str


DIFFICULTY_CONFIGS: Dict[str, DifficultyConfig] = {
    "Easy": DifficultyConfig(
        name="Easy",
        width=12,
        height=10,
        num_regions=12,
        clue_ratio=0.58,
        search_time_budget=3.0,
        search_node_limit=15000,
        description="12-region map on a 12x10 grid with 7 starting clues.",
    ),
    "Medium": DifficultyConfig(
        name="Medium",
        width=18,
        height=14,
        num_regions=20,
        clue_ratio=0.30,
        search_time_budget=4.0,
        search_node_limit=15000,
        description="20-region map on an 18x14 grid with 6 starting clues.",
    ),
    "Hard": DifficultyConfig(
        name="Hard",
        width=24,
        height=18,
        num_regions=30,
        clue_ratio=0.17,
        search_time_budget=5.0,
        search_node_limit=15000,
        description="30-region map on a 24x18 grid with 5 starting clues.",
    ),
}


@dataclass
class GraphValidationResult:
    """Detailed outcome of validating a region adjacency graph (and optional grid)."""

    is_valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    num_regions: int = 0
    num_edges: int = 0
    connected_components: int = 0


def color_name(color_index: Optional[int]) -> str:
    """Return human-readable name for a color index, or 'Uncolored' for None."""
    if color_index is None:
        return "Uncolored"
    if 0 <= color_index < NUM_COLORS:
        return COLORS[color_index]
    raise ValueError(f"Invalid color index: {color_index}")


def normalize_adj(adj: Dict[int, Iterable[int]]) -> Dict[int, Set[int]]:
    """Return a clean deep copy of an adjacency mapping with set neighbor collections."""
    return {region: set(neighbors) for region, neighbors in adj.items()}


def count_edges(adj: Dict[int, Iterable[int]]) -> int:
    """Count unique undirected edges in an adjacency dictionary."""
    seen: Set[Tuple[int, int]] = set()
    for u, neighbors in adj.items():
        if neighbors is None:
            continue
        for v in neighbors:
            if u == v:
                continue
            edge = (u, v) if u < v else (v, u)
            seen.add(edge)
    return len(seen)


def get_connected_components(adj: Dict[int, Iterable[int]]) -> List[Set[int]]:
    """Return connected components of an undirected graph using BFS."""
    visited: Set[int] = set()
    components: List[Set[int]] = []

    for start in adj:
        if start in visited:
            continue
        comp: Set[int] = set()
        queue = deque([start])
        visited.add(start)
        while queue:
            node = queue.popleft()
            comp.add(node)
            for nbr in adj.get(node) or ():
                if nbr in adj and nbr not in visited:
                    visited.add(nbr)
                    queue.append(nbr)
        components.append(comp)

    return components


def validate_adjacency_graph(
    adj: Optional[Dict[int, Iterable[int]]],
    expected_regions: Optional[int] = None,
) -> GraphValidationResult:
    """
    Validate structural integrity of an undirected region adjacency graph.

    Checks for missing/unexpected region IDs, invalid neighbor references,
    duplicate edges, self-loops, asymmetric edges, and disconnected graphs.
    """
    errors: List[str] = []
    warnings: List[str] = []

    if adj is None or not isinstance(adj, dict):
        return GraphValidationResult(
            is_valid=False,
            errors=["Adjacency graph must be a non-empty dictionary."],
        )

    if len(adj) == 0:
        return GraphValidationResult(
            is_valid=False,
            errors=["Adjacency graph contains no regions."],
        )

    region_ids = set(adj.keys())

    if expected_regions is not None:
        if expected_regions <= 0:
            errors.append(f"Expected region count must be positive, got {expected_regions}.")
        else:
            expected_set = set(range(expected_regions))
            missing = sorted(expected_set - region_ids)
            unexpected = sorted(region_ids - expected_set)
            if missing:
                errors.append(f"Missing region IDs: {missing}.")
            if unexpected:
                errors.append(f"Unexpected region IDs: {unexpected}.")

    for u, raw_neighbors in adj.items():
        if not isinstance(u, int):
            errors.append(f"Region ID must be an int, got {type(u).__name__}: {u!r}.")
            continue

        if raw_neighbors is None:
            errors.append(f"Neighbor collection for region {u} is None.")
            continue

        nbr_list = list(raw_neighbors)
        if len(nbr_list) != len(set(nbr_list)):
            errors.append(f"Duplicate neighbor entries found for region {u}.")

        for v in nbr_list:
            if not isinstance(v, int):
                errors.append(f"Invalid neighbor type for region {u}: {v!r}.")
                continue
            if v == u:
                errors.append(f"Self-loop detected on region {u}.")
                continue
            if v not in region_ids:
                errors.append(f"Region {u} references missing neighbor {v}.")
                continue
            peer_neighbors = adj.get(v)
            if peer_neighbors is None or u not in peer_neighbors:
                errors.append(
                    f"Asymmetric edge detected: {u} -> {v} has no reverse edge {v} -> {u}."
                )

    components = get_connected_components(adj)
    if len(adj) > 1 and len(components) > 1:
        warnings.append(f"Graph has {len(components)} disconnected components.")

    return GraphValidationResult(
        is_valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        num_regions=len(adj),
        num_edges=count_edges(adj),
        connected_components=len(components),
    )


def validate_grid_and_graph(
    grid: Optional[Sequence[Sequence[int]]],
    adj: Optional[Dict[int, Iterable[int]]],
    expected_regions: Optional[int] = None,
) -> GraphValidationResult:
    """
    Validate both a 2D region grid and its corresponding adjacency graph.

    Ensures all grid cells have valid region IDs, every region owns at least
    one cell, regions are internally contiguous, and graph edges match
    4-connected shared cell boundaries (excluding diagonal touches).
    """
    base_result = validate_adjacency_graph(adj, expected_regions=expected_regions)
    errors = list(base_result.errors)
    warnings = list(base_result.warnings)

    if grid is None or len(grid) == 0 or len(grid[0]) == 0:
        errors.append("Map grid is empty.")
        return GraphValidationResult(
            is_valid=False,
            errors=errors,
            warnings=warnings,
            num_regions=base_result.num_regions,
            num_edges=base_result.num_edges,
            connected_components=base_result.connected_components,
        )

    height = len(grid)
    width = len(grid[0])
    region_cells: Dict[int, List[Tuple[int, int]]] = {rid: [] for rid in (adj or {})}

    for y in range(height):
        if len(grid[y]) != width:
            errors.append(
                f"Inconsistent row width at row {y}: expected {width}, got {len(grid[y])}."
            )
            continue
        for x in range(width):
            rid = grid[y][x]
            if not isinstance(rid, int) or rid < 0:
                errors.append(f"Unassigned or invalid cell at ({x}, {y}): {rid!r}.")
            elif adj is not None and rid not in adj:
                errors.append(f"Cell ({x}, {y}) references unknown region {rid}.")
            elif rid in region_cells:
                region_cells[rid].append((x, y))

    for rid, cells in region_cells.items():
        if not cells:
            errors.append(f"Region {rid} has zero cells on the map grid.")
            continue

        cell_set = set(cells)
        visited = {cells[0]}
        queue = deque([cells[0]])
        while queue:
            cx, cy = queue.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nxt = (cx + dx, cy + dy)
                if nxt in cell_set and nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
        if len(visited) != len(cell_set):
            errors.append(f"Region {rid} is split into disconnected cell clusters.")

    if adj is not None and not any("Inconsistent row width" in e for e in errors):
        derived_edges: Set[Tuple[int, int]] = set()
        for y in range(height):
            for x in range(width):
                r1 = grid[y][x]
                if not isinstance(r1, int) or r1 < 0:
                    continue
                for dx, dy in ((1, 0), (0, 1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < width and 0 <= ny < height:
                        r2 = grid[ny][nx]
                        if isinstance(r2, int) and r2 >= 0 and r1 != r2:
                            derived_edges.add((r1, r2) if r1 < r2 else (r2, r1))

        graph_edges: Set[Tuple[int, int]] = set()
        for u, nbrs in adj.items():
            for v in (nbrs or ()):
                if isinstance(u, int) and isinstance(v, int) and u != v:
                    graph_edges.add((u, v) if u < v else (v, u))

        if derived_edges != graph_edges:
            missing_in_graph = sorted(derived_edges - graph_edges)
            extra_in_graph = sorted(graph_edges - derived_edges)
            if missing_in_graph:
                errors.append(f"Missing shared-border edges in graph: {missing_in_graph}.")
            if extra_in_graph:
                errors.append(
                    f"Graph contains edges without shared 4-connected borders: {extra_in_graph}."
                )

    if base_result.connected_components > 1:
        errors.append(
            f"Map region graph should be connected, found {base_result.connected_components} components."
        )

    return GraphValidationResult(
        is_valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        num_regions=base_result.num_regions,
        num_edges=base_result.num_edges,
        connected_components=base_result.connected_components,
    )


def find_conflicts(
    adj: Dict[int, Iterable[int]],
    assignment: Dict[int, Optional[int]],
) -> List[Tuple[int, int]]:
    """Return sorted list of conflicting adjacent region pairs (u < v) sharing a color."""
    conflicts: Set[Tuple[int, int]] = set()
    for u, color_u in assignment.items():
        if color_u is None or u not in adj:
            continue
        for v in adj[u]:
            if v in assignment and assignment[v] is not None and assignment[v] == color_u:
                conflicts.add((u, v) if u < v else (v, u))
    return sorted(conflicts)


def is_valid_coloring(
    adj: Dict[int, Iterable[int]],
    assignment: Dict[int, Optional[int]],
    partial: bool = False,
    max_colors: int = NUM_COLORS,
) -> Tuple[bool, List[str]]:
    """
    Validate a partial or complete coloring assignment against an adjacency graph.

    Returns (is_valid, list_of_error_messages).
    """
    errors: List[str] = []

    if not partial:
        missing = [r for r in adj if assignment.get(r) is None]
        if missing:
            errors.append(f"Uncolored regions remain: {sorted(missing)}.")

    used_colors: Set[int] = set()
    for region, color in assignment.items():
        if region not in adj:
            errors.append(f"Assignment references unknown region {region}.")
            continue
        if color is None:
            continue
        if not isinstance(color, int) or isinstance(color, bool) or not (0 <= color < NUM_COLORS):
            errors.append(f"Region {region} has invalid color {color!r}.")
        else:
            used_colors.add(color)

    if len(used_colors) > max_colors:
        errors.append(f"Coloring uses {len(used_colors)} distinct colors, exceeding limit {max_colors}.")

    for u, v in find_conflicts(adj, assignment):
        errors.append(
            f"Adjacent regions {u} and {v} share color {color_name(assignment.get(u))}."
        )

    return len(errors) == 0, errors


def compute_graph_metrics(adj: Dict[int, Iterable[int]]) -> Dict[str, float]:
    """Compute structural summary metrics for display and complexity analysis."""
    n = len(adj)
    if n == 0:
        return {
            "regions": 0,
            "edges": 0,
            "min_degree": 0,
            "max_degree": 0,
            "avg_degree": 0.0,
        }
    degrees = [len(set(nbrs)) for nbrs in adj.values()]
    return {
        "regions": n,
        "edges": count_edges(adj),
        "min_degree": min(degrees),
        "max_degree": max(degrees),
        "avg_degree": sum(degrees) / n,
    }
