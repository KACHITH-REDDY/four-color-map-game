"""Game state management for interactive Four-Color Map gameplay."""

from typing import Dict, List, Optional, Set, Tuple

from graph_utils import NUM_COLORS, color_name, find_conflicts, is_valid_coloring
from puzzle_manager import PuzzleData


class GameState:
    """
    Manages interactive puzzle state independently of rendering and solving algorithms.

    Enforces fixed clues, checks adjacency rules on every move, supports clearing
    player-colored regions, resets, and full victory verification.
    """

    def __init__(self, puzzle: PuzzleData):
        self.puzzle = puzzle
        self.adj: Dict[int, Set[int]] = puzzle.adj
        self.fixed_clues: Dict[int, int] = dict(puzzle.clues)

        self.player_colors: Dict[int, Optional[int]] = {}
        self.selected_color: Optional[int] = 0
        self.selected_region: Optional[int] = None
        self.move_count: int = 0
        self.invalid_move_count: int = 0
        self.completed: bool = False
        self.status_message: str = "Select a color and click a region to begin."

        self.reset_player_moves()

    @property
    def total_regions(self) -> int:
        return len(self.adj)

    @property
    def fixed_clue_count(self) -> int:
        return len(self.fixed_clues)

    @property
    def completed_regions(self) -> int:
        return sum(1 for color in self.player_colors.values() if color is not None)

    @property
    def remaining_regions(self) -> int:
        return self.total_regions - self.completed_regions

    @property
    def distinct_colors_used(self) -> int:
        return len({c for c in self.player_colors.values() if c is not None})

    def is_fixed_clue(self, region: int) -> bool:
        """Return True if `region` is a locked starting clue."""
        return region in self.fixed_clues

    def select_color(self, color_index: Optional[int]) -> None:
        """Set the currently active color brush (0..3) or None."""
        if color_index is not None and (not isinstance(color_index, int) or not (0 <= color_index < NUM_COLORS)):
            raise ValueError(f"Invalid color index: {color_index}")
        self.selected_color = color_index
        if color_index is not None:
            self.status_message = f"Selected color: {color_name(color_index)}."

    def select_region(self, region: Optional[int]) -> None:
        """Update the currently highlighted region."""
        if region is not None and region not in self.adj:
            raise ValueError(f"Unknown region ID: {region}")
        self.selected_region = region

    def can_assign_color(self, region: int, color: int) -> Tuple[bool, str]:
        """Validate whether `region` can legally receive `color` without changing state."""
        if region not in self.adj:
            return False, f"Region {region} does not exist on this map."

        if not isinstance(color, int) or isinstance(color, bool) or not (0 <= color < NUM_COLORS):
            return False, f"Invalid color choice: {color!r}."

        if self.is_fixed_clue(region):
            return (
                False,
                f"Region {region} is a fixed clue ({color_name(self.fixed_clues[region])}) and cannot be modified.",
            )

        conflicting_neighbors: List[int] = [
            nbr
            for nbr in sorted(self.adj[region])
            if self.player_colors.get(nbr) == color
        ]
        if conflicting_neighbors:
            nbr_str = ", ".join(str(n) for n in conflicting_neighbors)
            return (
                False,
                f"Invalid move: Region {region} cannot be {color_name(color)} because adjacent "
                f"Region(s) {nbr_str} already use {color_name(color)}.",
            )

        return True, f"Colored Region {region} {color_name(color)}."

    def assign_color(self, region: int, color: Optional[int] = None) -> Tuple[bool, str]:
        """
        Attempt to color `region` using `color` (or `self.selected_color`).

        Rejects invalid moves or clue edits while preserving the region's previous state.
        """
        if region in self.adj:
            self.selected_region = region

        chosen = self.selected_color if color is None else color
        if chosen is None:
            self.status_message = "Please select one of the four colors first."
            return False, self.status_message

        allowed, message = self.can_assign_color(region, chosen)
        if not allowed:
            self.invalid_move_count += 1
            self.status_message = message
            return False, message

        previous = self.player_colors.get(region)
        self.player_colors[region] = chosen
        if previous != chosen:
            self.move_count += 1
        self.completed = False
        self.status_message = message
        return True, message

    def clear_region(self, region: int) -> Tuple[bool, str]:
        """Remove a player's color from a non-clue region."""
        if region not in self.adj:
            return False, f"Region {region} does not exist."
        self.selected_region = region
        if self.is_fixed_clue(region):
            self.invalid_move_count += 1
            self.status_message = (
                f"Region {region} is a fixed clue and cannot be erased."
            )
            return False, self.status_message
        if self.player_colors.get(region) is None:
            self.status_message = f"Region {region} is already uncolored."
            return True, self.status_message

        self.player_colors[region] = None
        self.completed = False
        self.move_count += 1
        self.status_message = f"Cleared color from Region {region}."
        return True, self.status_message

    def reset_player_moves(self) -> None:
        """Clear all player-assigned colors while keeping fixed clues intact."""
        self.player_colors = {
            region: self.fixed_clues.get(region)
            for region in self.adj
        }
        self.selected_region = None
        self.move_count = 0
        self.invalid_move_count = 0
        self.completed = False
        self.status_message = (
            f"Board reset. {self.fixed_clue_count} fixed clues preserved; "
            f"{self.remaining_regions} regions remaining."
        )

    def check_solution(self) -> Tuple[bool, str]:
        """
        Verify complete puzzle victory conditions:
          1. Every region is colored.
          2. All fixed clues remain unchanged.
          3. No adjacent regions share a color.
        """
        # 1. Check fixed clues
        for region, expected_color in self.fixed_clues.items():
            if self.player_colors.get(region) != expected_color:
                self.completed = False
                self.status_message = f"Fixed clue mismatch on Region {region}."
                return False, self.status_message

        # 2. Check completeness
        uncolored = sorted(r for r, c in self.player_colors.items() if c is None)
        if uncolored:
            self.completed = False
            self.status_message = (
                f"{len(uncolored)} region(s) still need to be colored before checking."
            )
            return False, self.status_message

        # 3. Check adjacency constraints
        conflicts = find_conflicts(self.adj, self.player_colors)
        valid, errors = is_valid_coloring(self.adj, self.player_colors, partial=False)
        if not valid or conflicts:
            self.completed = False
            self.status_message = errors[0] if errors else "Adjacency conflict found."
            return False, self.status_message

        self.completed = True
        self.status_message = (
            f"Victory! All {self.total_regions} regions validly colored "
            f"using {self.distinct_colors_used} distinct colors!"
        )
        return True, self.status_message
