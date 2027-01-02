"""High-DPI Tkinter GUI and organic Canvas renderer for the Four-Color Map Game."""

import ctypes
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Dict, List, Optional, Tuple

from game_state import GameState
from graph_utils import DIFFICULTY_CONFIGS, color_name
from puzzle_manager import (
    VERSION_BACKTRACKING,
    VERSION_BRANCH_AND_BOUND,
    VERSION_NAMES,
    AlgorithmComparisonResult,
    PuzzleData,
    PuzzleManager,
)

# ---------------------------------------------------------------------------
# High-DPI Support (eliminates Windows blurry bitmap scaling)
# ---------------------------------------------------------------------------
def enable_dpi_awareness() -> None:
    """Enable Windows DPI awareness before creating Tk root so fonts & canvas stay HD."""
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            return
        except Exception:
            pass
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Refined Dark Studio Palette & Vibrant Map Colors
# ---------------------------------------------------------------------------
BG_DARK = "#090D16"
BG_PANEL = "#111827"
BG_CARD = "#1A2333"
BG_CARD_HOVER = "#212D42"
BG_CARD_ACTIVE = "#162A45"
BG_CANVAS = "#070B12"
BORDER_SUBTLE = "#2B3952"
BORDER_BRIGHT = "#475E84"

ACCENT_BLUE = "#38BDF8"
ACCENT_PURPLE = "#A855F7"
ACCENT_GREEN = "#10B981"
ACCENT_AMBER = "#F59E0B"
ACCENT_RED = "#EF4444"

TEXT_PRIMARY = "#F8FAFC"
TEXT_SECONDARY = "#CBD5E1"
TEXT_MUTED = "#94A3B8"

UNCOLORED_FILL = "#E5ECF6"
UNCOLORED_HOVER = "#F5F8FD"
UNCOLORED_TEXT = "#1E293B"
REGION_BORDER_COLOR = "#090D16"
CELL_GUIDE_COLOR = "#CBD5E1"
SELECTION_HIGHLIGHT_COLOR = "#F59E0B"
HOVER_HIGHLIGHT_COLOR = "#38BDF8"

COLOR_PALETTE: Dict[int, Dict[str, str]] = {
    0: {"name": "Red", "fill": "#EF4444", "hover": "#F87171", "dark": "#DC2626", "text": "#FFFFFF"},
    1: {"name": "Blue", "fill": "#3B82F6", "hover": "#60A5FA", "dark": "#2563EB", "text": "#FFFFFF"},
    2: {"name": "Green", "fill": "#10B981", "hover": "#34D399", "dark": "#059669", "text": "#022C22"},
    3: {"name": "Yellow", "fill": "#FACC15", "hover": "#FDE047", "dark": "#EAB308", "text": "#422006"},
}


class FourColorMapApp:
    """Main Tkinter desktop application hosting both playable algorithmic versions."""

    def __init__(self, root: tk.Tk, puzzle_manager: Optional[PuzzleManager] = None):
        enable_dpi_awareness()
        self.root = root
        self.puzzle_manager = puzzle_manager or PuzzleManager()

        # Compute display scaling factor so pixel layouts match Windows DPI cleanly
        try:
            dpi = float(self.root.winfo_fpixels("1i"))
        except tk.TclError:
            dpi = 96.0
        self._ui_scale: float = max(1.0, min(2.0, dpi / 96.0))

        self.root.title("Four-Color Map Challenge — DAA Project")
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        win_w = min(screen_w - 40, self._px(1320))
        win_h = min(screen_h - 60, self._px(840))
        self.root.geometry(f"{win_w}x{win_h}")
        self.root.minsize(min(screen_w - 40, self._px(1020)), min(screen_h - 60, self._px(680)))
        self.root.configure(bg=BG_DARK)

        self._configure_ttk_styles()

        self.selected_version: str = VERSION_BACKTRACKING
        self.selected_difficulty: str = "Medium"

        self.current_puzzle: Optional[PuzzleData] = None
        self.game_state: Optional[GameState] = None
        self.show_region_labels: bool = True
        self.organic_borders: bool = True
        self.eraser_mode: bool = False
        self._is_busy: bool = False
        self._hovered_region: Optional[int] = None

        # Canvas geometry cache for pixel hit-testing & polygon mapping
        self._cell_size: int = 24
        self._origin_x: int = 0
        self._origin_y: int = 0
        self._vertex_offsets: Dict[Tuple[int, int], Tuple[float, float]] = {}
        self._grid_signature: Optional[int] = None

        self._container = tk.Frame(self.root, bg=BG_DARK)
        self._container.pack(fill="both", expand=True)

        self._menu_frame: Optional[tk.Frame] = None
        self._game_frame: Optional[tk.Frame] = None
        self._canvas: Optional[tk.Canvas] = None

        # Dynamic game screen widget refs
        self._color_buttons: Dict[int, tk.Button] = {}
        self._eraser_btn: Optional[tk.Button] = None
        self._selected_color_label: Optional[tk.Label] = None
        self._status_label: Optional[tk.Label] = None
        self._metrics_labels: Dict[str, tk.Label] = {}
        self._progress_canvas: Optional[tk.Canvas] = None
        self._style_toggle_btn: Optional[tk.Button] = None
        self._stats_text: Optional[tk.Text] = None
        self._algo_info_text: Optional[tk.Text] = None
        self._version_badge: Optional[tk.Label] = None
        self._difficulty_badge: Optional[tk.Label] = None
        self._region_hover_label: Optional[tk.Label] = None

        self._bind_shortcuts()
        self.show_main_menu()

    def _px(self, value: int) -> int:
        """Scale a baseline 96-DPI pixel size to current display DPI."""
        return max(1, int(round(value * self._ui_scale)))

    def _configure_ttk_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Dark.Vertical.TScrollbar",
            background=BG_CARD,
            troughcolor=BG_DARK,
            bordercolor=BG_DARK,
            arrowcolor=TEXT_SECONDARY,
            relief="flat",
        )
        style.map("Dark.Vertical.TScrollbar", background=[("active", BORDER_BRIGHT)])

    def _bind_shortcuts(self) -> None:
        self.root.bind("1", lambda _e: self._shortcut_select_color(0))
        self.root.bind("2", lambda _e: self._shortcut_select_color(1))
        self.root.bind("3", lambda _e: self._shortcut_select_color(2))
        self.root.bind("4", lambda _e: self._shortcut_select_color(3))
        self.root.bind("0", lambda _e: self._shortcut_eraser())
        self.root.bind("<Key-l>", lambda _e: self._toggle_region_labels())
        self.root.bind("<Key-L>", lambda _e: self._toggle_region_labels())

    def _clear_container(self) -> None:
        for child in self._container.winfo_children():
            child.destroy()
        self._menu_frame = None
        self._game_frame = None
        self._canvas = None
        self._progress_canvas = None
        self._style_toggle_btn = None
        self._color_buttons.clear()
        self._metrics_labels.clear()

    def _add_hover_effect(self, widget: tk.Button, normal_bg: str, hover_bg: str) -> None:
        widget.bind("<Enter>", lambda _e: widget.configure(bg=hover_bg))
        widget.bind("<Leave>", lambda _e: widget.configure(bg=normal_bg))

    # ------------------------------------------------------------------
    # MAIN MENU SCREEN
    # ------------------------------------------------------------------
    def show_main_menu(self) -> None:
        """Display the main menu with Version 1, Version 2, difficulty, and help."""
        self._clear_container()

        menu = tk.Frame(self._container, bg=BG_DARK)
        menu.pack(fill="both", expand=True, padx=self._px(40), pady=self._px(24))
        self._menu_frame = menu

        # Title Header with crisp vector 4-color emblem
        header = tk.Frame(menu, bg=BG_DARK)
        header.pack(fill="x", pady=(self._px(4), self._px(18)))

        brand_row = tk.Frame(header, bg=BG_DARK)
        brand_row.pack()

        emblem_sz = self._px(42)
        emblem = tk.Canvas(
            brand_row,
            width=emblem_sz,
            height=emblem_sz,
            bg=BG_DARK,
            highlightthickness=0,
        )
        emblem.pack(side="left", padx=(0, self._px(14)))
        half = emblem_sz // 2
        pad = self._px(2)
        emblem.create_rectangle(pad, pad, half - 1, half - 1, fill=COLOR_PALETTE[0]["fill"], outline=BG_DARK, width=2)
        emblem.create_rectangle(half + 1, pad, emblem_sz - pad, half - 1, fill=COLOR_PALETTE[1]["fill"], outline=BG_DARK, width=2)
        emblem.create_rectangle(pad, half + 1, half - 1, emblem_sz - pad, fill=COLOR_PALETTE[2]["fill"], outline=BG_DARK, width=2)
        emblem.create_rectangle(half + 1, half + 1, emblem_sz - pad, emblem_sz - pad, fill=COLOR_PALETTE[3]["fill"], outline=BG_DARK, width=2)

        title_stack = tk.Frame(brand_row, bg=BG_DARK)
        title_stack.pack(side="left")

        tk.Label(
            title_stack,
            text="FOUR-COLOR MAP CHALLENGE",
            font=("Segoe UI", 24, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_DARK,
            anchor="w",
        ).pack(anchor="w")

        tk.Label(
            title_stack,
            text="Design & Analysis of Algorithms  •  Backtracking vs. Branch & Bound",
            font=("Segoe UI", 11),
            fg=ACCENT_BLUE,
            bg=BG_DARK,
            anchor="w",
        ).pack(anchor="w")

        # Section 1: Two Algorithmic Versions
        tk.Label(
            menu,
            text="1. CHOOSE ALGORITHMIC VERSION",
            font=("Segoe UI", 10, "bold"),
            fg=TEXT_MUTED,
            bg=BG_DARK,
            anchor="w",
        ).pack(fill="x", pady=(self._px(6), self._px(8)))

        versions_row = tk.Frame(menu, bg=BG_DARK)
        versions_row.pack(fill="x", pady=(0, self._px(18)))
        versions_row.columnconfigure(0, weight=1, uniform="ver")
        versions_row.columnconfigure(1, weight=1, uniform="ver")

        self._version_cards: Dict[str, tk.Frame] = {}
        self._version_inners: Dict[str, tk.Frame] = {}
        self._version_select_btns: Dict[str, tk.Button] = {}

        v1_card = self._create_version_card(
            parent=versions_row,
            version_key=VERSION_BACKTRACKING,
            badge="VERSION 1  •  CONSTRAINT SATISFACTION",
            title="Backtracking Map Game",
            body=(
                "Solves the Four-Color Map using recursive Backtracking, "
                "Minimum Remaining Values (MRV with highest-degree tie-breaking), "
                "and Forward Checking with incremental domain restoration.\n\n"
                "Goal: Find any valid coloring using at most 4 colors."
            ),
            accent=ACCENT_BLUE,
        )
        v1_card.grid(row=0, column=0, sticky="nsew", padx=(0, self._px(10)))

        v2_card = self._create_version_card(
            parent=versions_row,
            version_key=VERSION_BRANCH_AND_BOUND,
            badge="VERSION 2  •  COMBINATORIAL OPTIMIZATION",
            title="Branch & Bound Map Game",
            body=(
                "Solves the same graph-coloring problem using Branch and Bound "
                "with DSATUR branching, unused-color symmetry breaking, clique & saturation "
                "lower bounds, incumbent tracking, and bound pruning.\n\n"
                "Goal: Minimize the distinct colors used (<= 4) & prove optimality."
            ),
            accent=ACCENT_PURPLE,
        )
        v2_card.grid(row=0, column=1, sticky="nsew", padx=(self._px(10), 0))

        self._refresh_menu_version_cards()

        # Section 2: Difficulty Selection
        tk.Label(
            menu,
            text="2. SELECT DIFFICULTY",
            font=("Segoe UI", 10, "bold"),
            fg=TEXT_MUTED,
            bg=BG_DARK,
            anchor="w",
        ).pack(fill="x", pady=(0, self._px(8)))

        diff_frame = tk.Frame(
            menu,
            bg=BG_PANEL,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            padx=self._px(18),
            pady=self._px(14),
        )
        diff_frame.pack(fill="x", pady=(0, self._px(20)))

        diff_btns_row = tk.Frame(diff_frame, bg=BG_PANEL)
        diff_btns_row.pack()

        self._diff_buttons: Dict[str, tk.Button] = {}
        diff_subtitles = {
            "Easy": "Easy  •  12 Regions (7 Clues)",
            "Medium": "Medium  •  20 Regions (6 Clues)",
            "Hard": "Hard  •  30 Regions (5 Clues)",
        }
        for diff_name in ("Easy", "Medium", "Hard"):
            btn = tk.Button(
                diff_btns_row,
                text=diff_subtitles[diff_name],
                font=("Segoe UI", 10, "bold"),
                padx=self._px(18),
                pady=self._px(8),
                relief="flat",
                bd=0,
                cursor="hand2",
                command=lambda d=diff_name: self._select_menu_difficulty(d),
            )
            btn.pack(side="left", padx=self._px(8))
            self._diff_buttons[diff_name] = btn

        self._menu_diff_desc = tk.Label(
            diff_frame,
            text="",
            font=("Segoe UI", 10),
            fg=TEXT_SECONDARY,
            bg=BG_PANEL,
        )
        self._menu_diff_desc.pack(pady=(self._px(8), 0))
        self._refresh_menu_difficulty_buttons()

        # Section 3: Action Buttons
        actions = tk.Frame(menu, bg=BG_DARK)
        actions.pack(pady=(self._px(4), self._px(8)))

        start_btn = tk.Button(
            actions,
            text="▶  Start Game",
            font=("Segoe UI", 12, "bold"),
            bg=ACCENT_GREEN,
            fg="#022C22",
            activebackground="#059669",
            activeforeground="#FFFFFF",
            padx=self._px(28),
            pady=self._px(11),
            relief="flat",
            bd=0,
            cursor="hand2",
            command=self._start_game_from_menu,
        )
        start_btn.pack(side="left", padx=self._px(8))
        self._add_hover_effect(start_btn, ACCENT_GREEN, "#34D399")

        cmp_btn = tk.Button(
            actions,
            text="Compare Both Algorithms",
            font=("Segoe UI", 10, "bold"),
            bg=ACCENT_BLUE,
            fg="#082F49",
            activebackground="#0284C7",
            activeforeground="#FFFFFF",
            padx=self._px(18),
            pady=self._px(11),
            relief="flat",
            bd=0,
            cursor="hand2",
            command=self._open_comparison_dialog,
        )
        cmp_btn.pack(side="left", padx=self._px(8))
        self._add_hover_effect(cmp_btn, ACCENT_BLUE, "#7DD3FC")

        inst_btn = tk.Button(
            actions,
            text="Instructions",
            font=("Segoe UI", 10, "bold"),
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            activebackground=BG_CARD_HOVER,
            activeforeground=TEXT_PRIMARY,
            padx=self._px(18),
            pady=self._px(11),
            relief="flat",
            bd=0,
            cursor="hand2",
            command=self.show_instructions_modal,
        )
        inst_btn.pack(side="left", padx=self._px(8))
        self._add_hover_effect(inst_btn, BG_CARD, BG_CARD_HOVER)

        guide_btn = tk.Button(
            actions,
            text="Algorithm Guide",
            font=("Segoe UI", 10, "bold"),
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            activebackground=BG_CARD_HOVER,
            activeforeground=TEXT_PRIMARY,
            padx=self._px(18),
            pady=self._px(11),
            relief="flat",
            bd=0,
            cursor="hand2",
            command=self.show_algorithm_guide_modal,
        )
        guide_btn.pack(side="left", padx=self._px(8))
        self._add_hover_effect(guide_btn, BG_CARD, BG_CARD_HOVER)

        exit_btn = tk.Button(
            actions,
            text="Exit",
            font=("Segoe UI", 10, "bold"),
            bg="#450A0A",
            fg="#FCA5A5",
            activebackground=ACCENT_RED,
            activeforeground="#FFFFFF",
            padx=self._px(18),
            pady=self._px(11),
            relief="flat",
            bd=0,
            cursor="hand2",
            command=self.root.quit,
        )
        exit_btn.pack(side="left", padx=self._px(8))
        self._add_hover_effect(exit_btn, "#450A0A", "#7F1D1D")

        self._menu_loading_label = tk.Label(
            menu,
            text="",
            font=("Segoe UI", 10, "italic"),
            fg=ACCENT_AMBER,
            bg=BG_DARK,
        )
        self._menu_loading_label.pack(pady=(self._px(6), 0))

    def _create_version_card(
        self,
        parent: tk.Frame,
        version_key: str,
        badge: str,
        title: str,
        body: str,
        accent: str,
    ) -> tk.Frame:
        card = tk.Frame(
            parent,
            bg=BG_CARD,
            highlightthickness=2,
            highlightbackground=BORDER_SUBTLE,
            cursor="hand2",
        )
        self._version_cards[version_key] = card

        # Top colored accent bar for crisp modern card styling
        accent_bar = tk.Frame(card, bg=accent, height=self._px(4))
        accent_bar.pack(fill="x")

        inner = tk.Frame(card, bg=BG_CARD, padx=self._px(20), pady=self._px(16))
        inner.pack(fill="both", expand=True)
        self._version_inners[version_key] = inner

        lbl_badge = tk.Label(
            inner,
            text=badge,
            font=("Segoe UI", 8, "bold"),
            fg=accent,
            bg=BG_CARD,
            anchor="w",
        )
        lbl_badge.pack(fill="x")

        lbl_title = tk.Label(
            inner,
            text=title,
            font=("Segoe UI", 15, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
            anchor="w",
        )
        lbl_title.pack(fill="x", pady=(self._px(4), self._px(8)))

        lbl_body = tk.Label(
            inner,
            text=body,
            font=("Segoe UI", 10),
            fg=TEXT_SECONDARY,
            bg=BG_CARD,
            justify="left",
            wraplength=self._px(480),
            anchor="w",
        )
        lbl_body.pack(fill="x", expand=True)

        select_btn = tk.Button(
            inner,
            text="Select This Version",
            font=("Segoe UI", 9, "bold"),
            bg=accent,
            fg="#090D16",
            relief="flat",
            bd=0,
            padx=self._px(14),
            pady=self._px(6),
            cursor="hand2",
            command=lambda k=version_key: self._select_menu_version(k),
        )
        select_btn.pack(anchor="w", pady=(self._px(14), 0))
        self._version_select_btns[version_key] = select_btn

        for widget in (card, inner, lbl_badge, lbl_title, lbl_body):
            widget.bind("<Button-1>", lambda _e, k=version_key: self._select_menu_version(k))

        return card

    def _select_menu_version(self, version_key: str) -> None:
        self.selected_version = version_key
        self._refresh_menu_version_cards()

    def _refresh_menu_version_cards(self) -> None:
        for key, card in self._version_cards.items():
            is_selected = key == self.selected_version
            accent = ACCENT_BLUE if key == VERSION_BACKTRACKING else ACCENT_PURPLE
            bg = BG_CARD_ACTIVE if is_selected else BG_CARD
            card.configure(
                bg=bg,
                highlightbackground=accent if is_selected else BORDER_SUBTLE,
            )
            inner = self._version_inners[key]
            inner.configure(bg=bg)
            for sub in inner.winfo_children():
                if isinstance(sub, tk.Label):
                    sub.configure(bg=bg)
            self._version_select_btns[key].configure(
                text="✓ Selected" if is_selected else "Select This Version",
                bg=accent if is_selected else BORDER_SUBTLE,
                fg="#090D16" if is_selected else TEXT_PRIMARY,
            )

    def _select_menu_difficulty(self, difficulty: str) -> None:
        self.selected_difficulty = difficulty
        self._refresh_menu_difficulty_buttons()

    def _refresh_menu_difficulty_buttons(self) -> None:
        for name, btn in self._diff_buttons.items():
            if name == self.selected_difficulty:
                btn.configure(bg=ACCENT_BLUE, fg="#082F49")
            else:
                btn.configure(bg=BG_CARD, fg=TEXT_PRIMARY)
        cfg = DIFFICULTY_CONFIGS[self.selected_difficulty]
        self._menu_diff_desc.configure(text=cfg.description)

    # ------------------------------------------------------------------
    # PUZZLE GENERATION (THREAD-SAFE BACKGROUND EXECUTION)
    # ------------------------------------------------------------------
    def _start_game_from_menu(self) -> None:
        if self._is_busy:
            return
        self._is_busy = True
        if hasattr(self, "_menu_loading_label") and self._menu_loading_label.winfo_exists():
            self._menu_loading_label.configure(
                text=f"Generating {self.selected_difficulty} map and running {VERSION_NAMES[self.selected_version]}..."
            )
        self._launch_puzzle_generation(self.selected_difficulty, self.selected_version)

    def _launch_puzzle_generation(self, difficulty: str, version: str) -> None:
        def worker() -> None:
            try:
                puzzle = self.puzzle_manager.generate_puzzle(
                    difficulty=difficulty,
                    algorithm_version=version,
                )
                self.root.after(0, lambda: self._on_puzzle_ready(puzzle))
            except Exception as exc:  # noqa: BLE001
                err_msg = str(exc)
                self.root.after(0, lambda: self._on_generation_error(err_msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_puzzle_ready(self, puzzle: PuzzleData) -> None:
        self._is_busy = False
        self.current_puzzle = puzzle
        self.game_state = GameState(puzzle)
        self.eraser_mode = False
        self._hovered_region = None
        self._grid_signature = None
        self.show_game_screen()

    def _on_generation_error(self, err_msg: str) -> None:
        self._is_busy = False
        if hasattr(self, "_menu_loading_label") and self._menu_loading_label.winfo_exists():
            self._menu_loading_label.configure(text="")
        messagebox.showerror("Puzzle Generation Error", f"Could not generate puzzle:\n{err_msg}")

    # ------------------------------------------------------------------
    # GAMEPLAY SCREEN
    # ------------------------------------------------------------------
    def show_game_screen(self) -> None:
        """Render the shared interactive game screen for the active algorithm version."""
        if self.current_puzzle is None or self.game_state is None:
            self.show_main_menu()
            return

        self._clear_container()

        game = tk.Frame(self._container, bg=BG_DARK)
        game.pack(fill="both", expand=True)
        self._game_frame = game

        # Top Toolbar
        topbar = tk.Frame(
            game,
            bg=BG_PANEL,
            padx=self._px(16),
            pady=self._px(10),
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        topbar.pack(fill="x")

        ver_color = (
            ACCENT_BLUE
            if self.current_puzzle.algorithm_version == VERSION_BACKTRACKING
            else ACCENT_PURPLE
        )
        self._version_badge = tk.Label(
            topbar,
            text=VERSION_NAMES[self.current_puzzle.algorithm_version],
            font=("Segoe UI", 12, "bold"),
            fg=ver_color,
            bg=BG_PANEL,
        )
        self._version_badge.pack(side="left", padx=(0, self._px(12)))

        self._difficulty_badge = tk.Label(
            topbar,
            text=f"{self.current_puzzle.difficulty}  •  {self.current_puzzle.num_regions} Regions",
            font=("Segoe UI", 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
            padx=self._px(10),
            pady=self._px(4),
        )
        self._difficulty_badge.pack(side="left", padx=(0, self._px(12)))

        btn_specs = [
            ("Main Menu", BG_CARD, BG_CARD_HOVER, TEXT_PRIMARY, self._confirm_return_to_menu),
            ("Instructions", BG_CARD, BG_CARD_HOVER, TEXT_PRIMARY, self.show_instructions_modal),
            ("Compare Both", ACCENT_BLUE, "#7DD3FC", "#082F49", lambda: self._open_comparison_dialog(use_current_map=True)),
            ("Reset Moves", BG_CARD, BG_CARD_HOVER, TEXT_PRIMARY, self._confirm_reset),
            ("New Game", ACCENT_AMBER, "#FBBF24", "#422006", self._confirm_new_game),
            ("✓ Check Solution", ACCENT_GREEN, "#34D399", "#022C22", self._on_check_solution),
        ]
        for label, bg, hover_bg, fg, cmd in btn_specs:
            b = tk.Button(
                topbar,
                text=label,
                font=("Segoe UI", 9, "bold"),
                bg=bg,
                fg=fg,
                relief="flat",
                bd=0,
                padx=self._px(12),
                pady=self._px(6),
                cursor="hand2",
                command=cmd,
            )
            b.pack(side="right", padx=self._px(4))
            self._add_hover_effect(b, bg, hover_bg)

        # Main Body: Left = Interactive Map Canvas, Right = Controls & Algorithm Panel
        body = tk.Frame(game, bg=BG_DARK)
        body.pack(fill="both", expand=True, padx=self._px(14), pady=self._px(12))
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=0)
        body.rowconfigure(0, weight=1)

        # Left Canvas Pane
        canvas_card = tk.Frame(
            body,
            bg=BG_PANEL,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        canvas_card.grid(row=0, column=0, sticky="nsew", padx=(0, self._px(12)))
        canvas_card.rowconfigure(0, weight=1)
        canvas_card.columnconfigure(0, weight=1)

        self._canvas = tk.Canvas(canvas_card, bg=BG_CANVAS, highlightthickness=0, cursor="hand2")
        self._canvas.grid(row=0, column=0, sticky="nsew", padx=self._px(8), pady=self._px(8))
        self._canvas.bind("<Configure>", lambda _e: self._draw_map())
        self._canvas.bind("<Button-1>", self._on_canvas_left_click)
        self._canvas.bind("<Button-3>", self._on_canvas_right_click)
        self._canvas.bind("<Motion>", self._on_canvas_hover)
        self._canvas.bind("<Leave>", lambda _e: self._on_canvas_leave())

        # Bottom Legend / Region Inspector bar under canvas
        legend_bar = tk.Frame(canvas_card, bg=BG_PANEL, padx=self._px(12), pady=self._px(8))
        legend_bar.grid(row=1, column=0, sticky="ew")

        self._region_hover_label = tk.Label(
            legend_bar,
            text="Left-click: Color region  |  Right-click: Clear  |  [★] = Fixed Clue  |  L: Toggle IDs",
            font=("Segoe UI", 9),
            fg=TEXT_SECONDARY,
            bg=BG_PANEL,
            anchor="w",
        )
        self._region_hover_label.pack(side="left", fill="x", expand=True)

        self._style_toggle_btn = tk.Button(
            legend_bar,
            text="View: Organic Map",
            font=("Segoe UI", 8, "bold"),
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            padx=self._px(10),
            pady=self._px(4),
            cursor="hand2",
            command=self._toggle_map_style,
        )
        self._style_toggle_btn.pack(side="right", padx=(self._px(6), 0))
        self._add_hover_effect(self._style_toggle_btn, BG_CARD, BG_CARD_HOVER)

        id_btn = tk.Button(
            legend_bar,
            text="Toggle IDs (L)",
            font=("Segoe UI", 8, "bold"),
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            padx=self._px(10),
            pady=self._px(4),
            cursor="hand2",
            command=self._toggle_region_labels,
        )
        id_btn.pack(side="right")
        self._add_hover_effect(id_btn, BG_CARD, BG_CARD_HOVER)

        # Right Sidebar (DPI-scaled width + smooth vertical scrollbar)
        sidebar_w = self._px(405)
        sidebar_outer = tk.Frame(body, bg=BG_DARK, width=sidebar_w)
        sidebar_outer.grid(row=0, column=1, sticky="ns")
        sidebar_outer.grid_propagate(False)

        side_canvas = tk.Canvas(sidebar_outer, bg=BG_DARK, highlightthickness=0, width=sidebar_w - self._px(16))
        side_scroll = ttk.Scrollbar(
            sidebar_outer,
            orient="vertical",
            command=side_canvas.yview,
            style="Dark.Vertical.TScrollbar",
        )
        side_inner = tk.Frame(side_canvas, bg=BG_DARK)

        side_inner.bind(
            "<Configure>",
            lambda _e: side_canvas.configure(scrollregion=side_canvas.bbox("all")),
        )
        side_window = side_canvas.create_window((0, 0), window=side_inner, anchor="nw", width=sidebar_w - self._px(18))
        side_canvas.configure(yscrollcommand=side_scroll.set)
        side_canvas.pack(side="left", fill="both", expand=True)
        side_scroll.pack(side="right", fill="y")

        side_canvas.bind(
            "<MouseWheel>",
            lambda e: side_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"),
        )
        side_canvas.bind(
            "<Configure>",
            lambda e: side_canvas.itemconfigure(side_window, width=e.width),
        )

        self._build_sidebar(side_inner)
        self._refresh_game_ui()
        self.root.after_idle(self._draw_map)

    def _build_sidebar(self, parent: tk.Frame) -> None:
        # 1. Color Selection Panel
        color_panel = self._make_card(parent, "COLOR PALETTE  (Keys 1–4)")
        grid = tk.Frame(color_panel, bg=BG_PANEL)
        grid.pack(fill="x", pady=(self._px(4), self._px(6)))
        grid.columnconfigure(0, weight=1, uniform="clr")
        grid.columnconfigure(1, weight=1, uniform="clr")

        for idx in range(4):
            info = COLOR_PALETTE[idx]
            btn = tk.Button(
                grid,
                text=f"{idx + 1}. {info['name']}",
                font=("Segoe UI", 10, "bold"),
                bg=info["fill"],
                fg=info["text"],
                activebackground=info["hover"],
                activeforeground=info["text"],
                relief="flat",
                bd=0,
                pady=self._px(8),
                cursor="hand2",
                command=lambda c=idx: self._select_color(c),
            )
            btn.grid(row=idx // 2, column=idx % 2, sticky="ew", padx=self._px(4), pady=self._px(4))
            self._color_buttons[idx] = btn

        self._eraser_btn = tk.Button(
            color_panel,
            text="Eraser / Clear Region  (Key 0 or Right-Click)",
            font=("Segoe UI", 9, "bold"),
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            pady=self._px(6),
            cursor="hand2",
            command=self._select_eraser,
        )
        self._eraser_btn.pack(fill="x", padx=self._px(4), pady=(self._px(2), self._px(6)))

        self._selected_color_label = tk.Label(
            color_panel,
            text="Active Brush: Red",
            font=("Segoe UI", 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
            pady=self._px(6),
        )
        self._selected_color_label.pack(fill="x", padx=self._px(4))

        # 2. Progress & Status Panel
        prog_panel = self._make_card(parent, "GAME PROGRESS & STATUS")

        # Visual progress bar
        self._progress_canvas = tk.Canvas(
            prog_panel,
            height=self._px(10),
            bg=BG_CARD,
            highlightthickness=0,
        )
        self._progress_canvas.pack(fill="x", padx=self._px(3), pady=(self._px(2), self._px(8)))

        stats_grid = tk.Frame(prog_panel, bg=BG_PANEL)
        stats_grid.pack(fill="x")
        stats_grid.columnconfigure(0, weight=1, uniform="m")
        stats_grid.columnconfigure(1, weight=1, uniform="m")

        metric_defs = [
            ("total", "Total Regions"),
            ("completed", "Completed"),
            ("remaining", "Remaining"),
            ("clues", "Fixed Clues"),
            ("colors_used", "Colors Used"),
            ("moves", "Valid / Invalid"),
        ]
        for i, (key, title) in enumerate(metric_defs):
            box = tk.Frame(stats_grid, bg=BG_CARD, padx=self._px(10), pady=self._px(6))
            box.grid(row=i // 2, column=i % 2, sticky="ew", padx=self._px(3), pady=self._px(3))
            tk.Label(box, text=title, font=("Segoe UI", 8), fg=TEXT_MUTED, bg=BG_CARD, anchor="w").pack(fill="x")
            val_lbl = tk.Label(box, text="0", font=("Segoe UI", 11, "bold"), fg=TEXT_PRIMARY, bg=BG_CARD, anchor="w")
            val_lbl.pack(fill="x")
            self._metrics_labels[key] = val_lbl

        self._status_label = tk.Label(
            prog_panel,
            text="",
            font=("Segoe UI", 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
            wraplength=self._px(345),
            justify="left",
            padx=self._px(10),
            pady=self._px(8),
            anchor="w",
        )
        self._status_label.pack(fill="x", pady=(self._px(6), 0))

        # 3. Algorithm Statistics Panel
        algo_stats_panel = self._make_card(parent, "MEASURED ALGORITHM STATISTICS")
        self._stats_text = tk.Text(
            algo_stats_panel,
            height=11,
            font=("Consolas", 9),
            bg=BG_CANVAS,
            fg=TEXT_PRIMARY,
            relief="flat",
            padx=self._px(10),
            pady=self._px(8),
            wrap="word",
            state="disabled",
        )
        self._stats_text.pack(fill="x")

        # 4. Algorithm Explanation Panel
        algo_info_panel = self._make_card(parent, "ALGORITHM EXPLANATION  (DAA VIVA)")
        self._algo_info_text = tk.Text(
            algo_info_panel,
            height=9,
            font=("Segoe UI", 9),
            bg=BG_CANVAS,
            fg=TEXT_SECONDARY,
            relief="flat",
            padx=self._px(10),
            pady=self._px(8),
            wrap="word",
            state="disabled",
        )
        self._algo_info_text.pack(fill="x")

    def _make_card(self, parent: tk.Frame, title: str) -> tk.Frame:
        card = tk.Frame(
            parent,
            bg=BG_PANEL,
            padx=self._px(12),
            pady=self._px(10),
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        card.pack(fill="x", pady=(0, self._px(10)))
        tk.Label(
            card,
            text=title,
            font=("Segoe UI", 9, "bold"),
            fg=ACCENT_BLUE,
            bg=BG_PANEL,
            anchor="w",
        ).pack(fill="x", pady=(0, self._px(4)))
        return card

    # ------------------------------------------------------------------
    # CANVAS ORGANIC TESSELLATION & HD MAP RENDERING
    # ------------------------------------------------------------------
    def _ensure_vertex_offsets(self, cols: int, rows: int, grid: List[List[int]]) -> None:
        """
        Compute deterministic jitter offsets for interior grid vertices so adjacent
        regions share seamless organic coastlines without gaps or overlaps.
        """
        sig = hash(tuple(tuple(row) for row in grid))
        if sig == self._grid_signature and self._vertex_offsets:
            return
        self._grid_signature = sig
        self._vertex_offsets = {}
        for vy in range(rows + 1):
            for vx in range(cols + 1):
                if vx == 0 or vx == cols or vy == 0 or vy == rows:
                    self._vertex_offsets[(vx, vy)] = (0.0, 0.0)
                else:
                    # Deterministic trigonometric pseudo-random hash in [-0.16, +0.16]
                    h1 = ((vx * 73856093) ^ (vy * 19349663) ^ (sig & 0xFFFF)) & 0xFF
                    h2 = ((vx * 83492791) ^ (vy * 2971215073) ^ ((sig >> 8) & 0xFFFF)) & 0xFF
                    dx = ((h1 / 255.0) - 0.5) * 0.32
                    dy = ((h2 / 255.0) - 0.5) * 0.32
                    self._vertex_offsets[(vx, vy)] = (dx, dy)

    def _corner_px(self, vx: int, vy: int, ox: int, oy: int, cell_size: int) -> Tuple[float, float]:
        if self.organic_borders:
            dx, dy = self._vertex_offsets.get((vx, vy), (0.0, 0.0))
        else:
            dx, dy = 0.0, 0.0
        return ox + (vx + dx) * cell_size, oy + (vy + dy) * cell_size

    def _draw_map(self) -> None:
        if self._canvas is None or self.current_puzzle is None or self.game_state is None:
            return

        canvas = self._canvas
        canvas.delete("all")

        cw = max(canvas.winfo_width(), 240)
        ch = max(canvas.winfo_height(), 240)
        grid = self.current_puzzle.grid
        rows = self.current_puzzle.height
        cols = self.current_puzzle.width

        self._ensure_vertex_offsets(cols, rows, grid)

        padding = self._px(24)
        cell_size = max(12, min((cw - 2 * padding) // cols, (ch - 2 * padding) // rows))
        map_w = cols * cell_size
        map_h = rows * cell_size
        ox = (cw - map_w) // 2
        oy = (ch - map_h) // 2

        self._cell_size = cell_size
        self._origin_x = ox
        self._origin_y = oy

        player_colors = self.game_state.player_colors
        selected_region = self.game_state.selected_region
        hovered_region = self._hovered_region

        # Subtle elevation drop shadow behind map
        sh = self._px(6)
        canvas.create_rectangle(
            ox + sh,
            oy + sh,
            ox + map_w + sh,
            oy + map_h + sh,
            fill="#030508",
            outline="",
        )

        # 1. Fill seamless territory polygons (tagged with region ID for exact hit-testing)
        for y in range(rows):
            for x in range(cols):
                rid = grid[y][x]
                c_idx = player_colors.get(rid)
                is_hovered = rid == hovered_region and not self.game_state.is_fixed_clue(rid)

                if c_idx is not None:
                    fill = COLOR_PALETTE[c_idx]["hover"] if is_hovered else COLOR_PALETTE[c_idx]["fill"]
                else:
                    fill = UNCOLORED_HOVER if is_hovered else UNCOLORED_FILL

                p_tl = self._corner_px(x, y, ox, oy, cell_size)
                p_tr = self._corner_px(x + 1, y, ox, oy, cell_size)
                p_br = self._corner_px(x + 1, y + 1, ox, oy, cell_size)
                p_bl = self._corner_px(x, y + 1, ox, oy, cell_size)

                # In Grid View, show faint cell guides on uncolored cells; in Organic View keep seamless
                outline = CELL_GUIDE_COLOR if (not self.organic_borders and c_idx is None) else fill
                canvas.create_polygon(
                    p_tl[0], p_tl[1],
                    p_tr[0], p_tr[1],
                    p_br[0], p_br[1],
                    p_bl[0], p_bl[1],
                    fill=fill,
                    outline=outline,
                    width=1,
                    tags=(f"region_{rid}", "map_cell"),
                )

        # 2. Draw crisp dark region boundaries with round caps/joins (no corner notches)
        border_w = max(2, round(2.6 * self._ui_scale))
        for y in range(rows):
            for x in range(cols):
                rid = grid[y][x]
                p_tl = self._corner_px(x, y, ox, oy, cell_size)
                p_tr = self._corner_px(x + 1, y, ox, oy, cell_size)
                p_br = self._corner_px(x + 1, y + 1, ox, oy, cell_size)
                p_bl = self._corner_px(x, y + 1, ox, oy, cell_size)

                if y == 0 or grid[y - 1][x] != rid:
                    canvas.create_line(p_tl[0], p_tl[1], p_tr[0], p_tr[1], fill=REGION_BORDER_COLOR, width=border_w, capstyle=tk.ROUND, joinstyle=tk.ROUND)
                if x == 0 or grid[y][x - 1] != rid:
                    canvas.create_line(p_tl[0], p_tl[1], p_bl[0], p_bl[1], fill=REGION_BORDER_COLOR, width=border_w, capstyle=tk.ROUND, joinstyle=tk.ROUND)
                if y == rows - 1 or grid[y + 1][x] != rid:
                    canvas.create_line(p_bl[0], p_bl[1], p_br[0], p_br[1], fill=REGION_BORDER_COLOR, width=border_w, capstyle=tk.ROUND, joinstyle=tk.ROUND)
                if x == cols - 1 or grid[y][x + 1] != rid:
                    canvas.create_line(p_tr[0], p_tr[1], p_br[0], p_br[1], fill=REGION_BORDER_COLOR, width=border_w, capstyle=tk.ROUND, joinstyle=tk.ROUND)

        # 3. Draw subtle hover halo & bold selected region perimeter
        for highlight_rid, h_color, h_width in (
            (hovered_region, HOVER_HIGHLIGHT_COLOR, max(2, round(2.5 * self._ui_scale))),
            (selected_region, SELECTION_HIGHLIGHT_COLOR, max(3, round(3.5 * self._ui_scale))),
        ):
            if highlight_rid is None:
                continue
            for (x, y) in self.current_puzzle.region_cells.get(highlight_rid, ()):
                p_tl = self._corner_px(x, y, ox, oy, cell_size)
                p_tr = self._corner_px(x + 1, y, ox, oy, cell_size)
                p_br = self._corner_px(x + 1, y + 1, ox, oy, cell_size)
                p_bl = self._corner_px(x, y + 1, ox, oy, cell_size)
                if y == 0 or grid[y - 1][x] != highlight_rid:
                    canvas.create_line(p_tl[0], p_tl[1], p_tr[0], p_tr[1], fill=h_color, width=h_width, capstyle=tk.ROUND)
                if x == 0 or grid[y][x - 1] != highlight_rid:
                    canvas.create_line(p_tl[0], p_tl[1], p_bl[0], p_bl[1], fill=h_color, width=h_width, capstyle=tk.ROUND)
                if y == rows - 1 or grid[y + 1][x] != highlight_rid:
                    canvas.create_line(p_bl[0], p_bl[1], p_br[0], p_br[1], fill=h_color, width=h_width, capstyle=tk.ROUND)
                if x == cols - 1 or grid[y][x + 1] != highlight_rid:
                    canvas.create_line(p_tr[0], p_tr[1], p_br[0], p_br[1], fill=h_color, width=h_width, capstyle=tk.ROUND)

        # 4. Crisp Fixed-Clue Badges & Region IDs centered inside each region
        for rid, cells in self.current_puzzle.region_cells.items():
            if not cells:
                continue
            cx_avg, cy_avg = self.current_puzzle.centers.get(rid, cells[0])
            anchor_x, anchor_y = min(
                cells,
                key=lambda pt: (pt[0] - cx_avg) ** 2 + (pt[1] - cy_avg) ** 2,
            )
            # Average the 4 corners of anchor cell so label sits neatly at visual polygon center
            p_tl = self._corner_px(anchor_x, anchor_y, ox, oy, cell_size)
            p_br = self._corner_px(anchor_x + 1, anchor_y + 1, ox, oy, cell_size)
            px = (p_tl[0] + p_br[0]) / 2.0
            py = (p_tl[1] + p_br[1]) / 2.0

            c_idx = player_colors.get(rid)
            text_color = COLOR_PALETTE[c_idx]["text"] if c_idx is not None else UNCOLORED_TEXT
            is_clue = self.game_state.is_fixed_clue(rid)

            if is_clue:
                badge_r = max(self._px(8), min(self._px(16), cell_size * 0.40))
                canvas.create_oval(
                    px - badge_r,
                    py - badge_r,
                    px + badge_r,
                    py + badge_r,
                    fill="#090D16",
                    outline="#FACC15",
                    width=max(2, round(1.8 * self._ui_scale)),
                )
                label_txt = f"{rid}★" if self.show_region_labels else "★"
                font_sz = max(7, min(11, int(cell_size * 0.25 / self._ui_scale) + 2))
                canvas.create_text(
                    px,
                    py,
                    text=label_txt,
                    fill="#FDE047",
                    font=("Segoe UI", font_sz, "bold"),
                )
            elif self.show_region_labels:
                font_sz = max(8, min(12, int(cell_size * 0.28 / self._ui_scale) + 2))
                canvas.create_text(
                    px,
                    py,
                    text=str(rid),
                    fill=text_color,
                    font=("Segoe UI", font_sz, "bold"),
                )

    def _region_at_pixel(self, px: int, py: int) -> Optional[int]:
        if self.current_puzzle is None:
            return None
        # Check exact rendered polygon under cursor first (accurate along organic borders)
        if self._canvas is not None:
            hits = self._canvas.find_overlapping(px, py, px, py)
            for item in reversed(hits):
                for tag in self._canvas.gettags(item):
                    if tag.startswith("region_"):
                        try:
                            return int(tag.split("_", 1)[1])
                        except ValueError:
                            pass

        # Fallback to grid coordinates
        gx = (px - self._origin_x) // self._cell_size
        gy = (py - self._origin_y) // self._cell_size
        if 0 <= gx < self.current_puzzle.width and 0 <= gy < self.current_puzzle.height:
            return self.current_puzzle.grid[gy][gx]
        return None

    def _on_canvas_hover(self, event: tk.Event) -> None:
        if self.game_state is None or self._region_hover_label is None:
            return
        rid = self._region_at_pixel(event.x, event.y)
        if rid != self._hovered_region:
            self._hovered_region = rid
            self._draw_map()

        if rid is None:
            self._region_hover_label.configure(
                text="Left-click: Color region  |  Right-click: Clear  |  [★] = Fixed Clue  |  L: Toggle IDs"
            )
            return
        cur = self.game_state.player_colors.get(rid)
        deg = len(self.game_state.adj.get(rid, ()))
        clue_tag = " [FIXED CLUE]" if self.game_state.is_fixed_clue(rid) else ""
        self._region_hover_label.configure(
            text=f"Region {rid}{clue_tag}  |  Neighbors: {deg}  |  Current: {color_name(cur)}"
        )

    def _on_canvas_leave(self) -> None:
        if self._hovered_region is not None:
            self._hovered_region = None
            self._draw_map()
        if self._region_hover_label is not None:
            self._region_hover_label.configure(
                text="Left-click: Color region  |  Right-click: Clear  |  [★] = Fixed Clue  |  L: Toggle IDs"
            )

    def _on_canvas_left_click(self, event: tk.Event) -> None:
        if self.game_state is None:
            return
        rid = self._region_at_pixel(event.x, event.y)
        if rid is None:
            return

        if self.eraser_mode:
            ok, _ = self.game_state.clear_region(rid)
        else:
            ok, _ = self.game_state.assign_color(rid)

        self._draw_map()
        self._refresh_game_ui(is_error=not ok)

    def _on_canvas_right_click(self, event: tk.Event) -> None:
        if self.game_state is None:
            return
        rid = self._region_at_pixel(event.x, event.y)
        if rid is None:
            return
        ok, _ = self.game_state.clear_region(rid)
        self._draw_map()
        self._refresh_game_ui(is_error=not ok)

    # ------------------------------------------------------------------
    # GAME CONTROLS & UI REFRESH
    # ------------------------------------------------------------------
    def _shortcut_select_color(self, color_idx: int) -> None:
        if self.game_state is not None and self._game_frame is not None:
            self._select_color(color_idx)

    def _shortcut_eraser(self) -> None:
        if self.game_state is not None and self._game_frame is not None:
            self._select_eraser()

    def _select_color(self, color_idx: int) -> None:
        if self.game_state is None:
            return
        self.eraser_mode = False
        self.game_state.select_color(color_idx)
        self._refresh_game_ui()

    def _select_eraser(self) -> None:
        if self.game_state is None:
            return
        self.eraser_mode = True
        self.game_state.status_message = "Eraser active: click a non-clue region to clear its color."
        self._refresh_game_ui()

    def _toggle_region_labels(self) -> None:
        if self._game_frame is None or self._canvas is None:
            return
        self.show_region_labels = not self.show_region_labels
        self._draw_map()

    def _toggle_map_style(self) -> None:
        if self._game_frame is None or self._canvas is None:
            return
        self.organic_borders = not self.organic_borders
        if self._style_toggle_btn is not None:
            self._style_toggle_btn.configure(
                text="View: Organic Map" if self.organic_borders else "View: BFS Grid"
            )
        self._draw_map()

    def _refresh_game_ui(self, is_error: bool = False) -> None:
        if self.game_state is None or self.current_puzzle is None:
            return

        # Highlight active color button / eraser
        active_color = None if self.eraser_mode else self.game_state.selected_color
        for idx, btn in self._color_buttons.items():
            info = COLOR_PALETTE[idx]
            if idx == active_color:
                btn.configure(
                    text=f"● {idx + 1}. {info['name']}",
                    relief="solid",
                    bd=2,
                )
            else:
                btn.configure(
                    text=f"{idx + 1}. {info['name']}",
                    relief="flat",
                    bd=0,
                )

        if self._eraser_btn is not None:
            self._eraser_btn.configure(
                bg=ACCENT_AMBER if self.eraser_mode else BG_CARD,
                fg="#422006" if self.eraser_mode else TEXT_PRIMARY,
            )

        if self._selected_color_label is not None:
            if self.eraser_mode:
                self._selected_color_label.configure(
                    text="Active Brush: ERASER (Clear)",
                    fg=ACCENT_AMBER,
                )
            elif active_color is not None:
                c_info = COLOR_PALETTE[active_color]
                self._selected_color_label.configure(
                    text=f"Active Brush: {c_info['name']}",
                    fg=c_info["fill"],
                )

        # Progress metrics & progress bar
        gs = self.game_state
        self._metrics_labels["total"].configure(text=str(gs.total_regions))
        self._metrics_labels["completed"].configure(text=str(gs.completed_regions))
        self._metrics_labels["remaining"].configure(text=str(gs.remaining_regions))
        self._metrics_labels["clues"].configure(text=str(gs.fixed_clue_count))
        self._metrics_labels["colors_used"].configure(text=f"{gs.distinct_colors_used} / 4")
        self._metrics_labels["moves"].configure(text=f"{gs.move_count} / {gs.invalid_move_count}")

        if self._progress_canvas is not None:
            self._progress_canvas.delete("all")
            pw = max(self._progress_canvas.winfo_width(), self._px(300))
            ph = self._px(10)
            ratio = (gs.completed_regions / gs.total_regions) if gs.total_regions > 0 else 0.0
            fill_col = ACCENT_GREEN if gs.completed else ACCENT_BLUE
            self._progress_canvas.create_rectangle(0, 0, pw, ph, fill=BG_CARD, outline="")
            if ratio > 0:
                self._progress_canvas.create_rectangle(0, 0, int(pw * ratio), ph, fill=fill_col, outline="")

        # Status banner
        if self._status_label is not None:
            bg = "#450A0A" if is_error else ("#064E3B" if gs.completed else BG_CARD)
            fg = "#FCA5A5" if is_error else ("#A7F3D0" if gs.completed else TEXT_PRIMARY)
            self._status_label.configure(text=gs.status_message, bg=bg, fg=fg)

        self._populate_algorithm_panels()

    def _populate_algorithm_panels(self) -> None:
        if self.current_puzzle is None:
            return

        puzzle = self.current_puzzle

        # Measured Statistics
        if self._stats_text is not None:
            if puzzle.algorithm_version == VERSION_BACKTRACKING and puzzle.backtracking_stats:
                s = puzzle.backtracking_stats
                stats_str = (
                    f"Algorithm        : Backtracking + MRV + FC\n"
                    f"Map Size         : {puzzle.width}x{puzzle.height} ({puzzle.num_regions} regions, {int(puzzle.graph_metrics['edges'])} edges)\n"
                    f"Status           : {'Solved' if s.solved else 'Failed'}\n"
                    f"Colors Used      : {s.colors_used} (<= 4 valid)\n"
                    f"Recursive Calls  : {s.recursive_calls}\n"
                    f"Search Nodes     : {s.search_nodes}\n"
                    f"Assignments Tried: {s.assignments_attempted}\n"
                    f"Backtracks       : {s.backtracks}\n"
                    f"FC Failures      : {s.forward_checking_failures}\n"
                    f"Pruned States    : {s.pruned_states}\n"
                    f"Constraint Checks: {s.constraint_checks}\n"
                    f"Solve Time       : {s.execution_time * 1000:.3f} ms\n"
                    f"Clue Note        : {puzzle.clue_note}"
                )
            elif puzzle.branch_bound_stats:
                s = puzzle.branch_bound_stats
                stats_str = (
                    f"Algorithm        : Branch & Bound (Min Colors)\n"
                    f"Map Size         : {puzzle.width}x{puzzle.height} ({puzzle.num_regions} regions, {int(puzzle.graph_metrics['edges'])} edges)\n"
                    f"Status           : {'Solved' if s.solved else 'Failed'}\n"
                    f"Optimality Proven: {'Yes (Exact Min)' if s.optimality_proven else 'No (Budget Limit)'}\n"
                    f"Best Colors Found: {s.best_num_colors} (Clique LB={s.clique_lower_bound})\n"
                    f"Initial Incumbent: {s.initial_incumbent_colors}\n"
                    f"Expanded States  : {s.expanded_states}\n"
                    f"Generated States : {s.generated_states}\n"
                    f"Pruned States    : {s.pruned_states} (Bound={s.pruned_by_bound}, Constr={s.pruned_by_constraint})\n"
                    f"Incumbent Updates: {s.incumbent_improvements}\n"
                    f"Solve Time       : {s.execution_time * 1000:.3f} ms\n"
                    f"Clue Note        : {puzzle.clue_note}"
                )
            else:
                stats_str = "No statistics recorded."

            self._stats_text.configure(state="normal")
            self._stats_text.delete("1.0", "end")
            self._stats_text.insert("1.0", stats_str)
            self._stats_text.configure(state="disabled")

        # Viva Explanation
        if self._algo_info_text is not None:
            if puzzle.algorithm_version == VERSION_BACKTRACKING:
                info_str = (
                    "VERSION 1: BACKTRACKING MAP GAME\n"
                    "• Recursive Search: Explores region color assignments depth-first.\n"
                    "• MRV Heuristic: Picks the uncolored region with fewest legal colors "
                    "(ties broken by highest degree) to detect conflicts early.\n"
                    "• Forward Checking: Removes the assigned color from uncolored neighbors' "
                    "domains immediately; backtracks if any neighbor hits 0 options.\n"
                    "• Backtracking: Restores pruned domains and tries the next legal color.\n"
                    "• Worst-Case Time: O(4^V), though MRV+FC makes planar maps very fast."
                )
            else:
                info_str = (
                    "VERSION 2: BRANCH & BOUND MAP GAME\n"
                    "• State-Space Search: Each state tracks partial coloring, distinct colors used, "
                    "and an admissible lower bound.\n"
                    "• Objective & Cost: Minimize distinct colors used (capped at 4).\n"
                    "• Lower Bound: max(colors used, clique LB, saturation lookahead) — never overestimates.\n"
                    "• Incumbent: Best valid coloring found so far (seeded by DSATUR greedy).\n"
                    "• Pruning: Discards states whose lower bound >= incumbent or violate constraints.\n"
                    "• Worst-Case Time: Exponential in V; clique/bound pruning cuts symmetric branches."
                )

            self._algo_info_text.configure(state="normal")
            self._algo_info_text.delete("1.0", "end")
            self._algo_info_text.insert("1.0", info_str)
            self._algo_info_text.configure(state="disabled")

    def _on_check_solution(self) -> None:
        if self.game_state is None:
            return
        won, msg = self.game_state.check_solution()
        self._refresh_game_ui(is_error=not won)
        if won:
            messagebox.showinfo(
                "Puzzle Solved!",
                f"{msg}\n\n"
                f"Version: {VERSION_NAMES[self.current_puzzle.algorithm_version]}\n"
                f"Difficulty: {self.current_puzzle.difficulty}\n"
                f"Valid Moves: {self.game_state.move_count} | Invalid Attempts: {self.game_state.invalid_move_count}",
            )
        else:
            messagebox.showwarning("Solution Incomplete or Invalid", msg)

    def _has_unsaved_progress(self) -> bool:
        return (
            self.game_state is not None
            and self.game_state.move_count > 0
            and not self.game_state.completed
        )

    def _confirm_reset(self) -> None:
        if self.game_state is None:
            return
        if self._has_unsaved_progress():
            if not messagebox.askyesno(
                "Confirm Reset",
                "Clear all your colored regions and restore the initial fixed clues?",
            ):
                return
        self.game_state.reset_player_moves()
        self._draw_map()
        self._refresh_game_ui()

    def _confirm_new_game(self) -> None:
        if self.current_puzzle is None or self._is_busy:
            return
        if self._has_unsaved_progress():
            if not messagebox.askyesno(
                "Confirm New Game",
                "Generate a brand-new map? Your current progress will be lost.",
            ):
                return
        self._is_busy = True
        if self._status_label is not None:
            self._status_label.configure(text="Generating new map...", bg=BG_CARD, fg=ACCENT_AMBER)
        self._launch_puzzle_generation(
            self.current_puzzle.difficulty,
            self.current_puzzle.algorithm_version,
        )

    def _confirm_return_to_menu(self) -> None:
        if self._has_unsaved_progress():
            if not messagebox.askyesno(
                "Return to Main Menu",
                "Return to the Main Menu? Your current puzzle progress will be lost.",
            ):
                return
        self.show_main_menu()

    # ------------------------------------------------------------------
    # FAIR ALGORITHM COMPARISON MODAL
    # ------------------------------------------------------------------
    def _open_comparison_dialog(self, use_current_map: bool = False) -> None:
        if self._is_busy:
            return
        self._is_busy = True

        def worker() -> None:
            try:
                if use_current_map and self.current_puzzle is not None:
                    result = self.puzzle_manager.compare_algorithms(
                        adj=self.current_puzzle.adj,
                        grid=self.current_puzzle.grid,
                        difficulty=self.current_puzzle.difficulty,
                        clues={},
                    )
                else:
                    result = self.puzzle_manager.compare_algorithms(
                        difficulty=self.selected_difficulty,
                        clues={},
                    )
                self.root.after(0, lambda: self._show_comparison_window(result))
            except Exception as exc:  # noqa: BLE001
                err_msg = str(exc)
                self.root.after(
                    0,
                    lambda: (
                        setattr(self, "_is_busy", False),
                        messagebox.showerror("Comparison Error", err_msg),
                    ),
                )

        threading.Thread(target=worker, daemon=True).start()

    def _show_comparison_window(self, res: AlgorithmComparisonResult) -> None:
        self._is_busy = False
        win = tk.Toplevel(self.root)
        win.title("Fair Algorithm Comparison — Backtracking vs Branch & Bound")
        win.geometry(f"{self._px(800)}x{self._px(580)}")
        win.configure(bg=BG_DARK)
        win.transient(self.root)

        tk.Label(
            win,
            text="Fair Side-by-Side Comparison (Identical Adjacency Graph)",
            font=("Segoe UI", 14, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_DARK,
        ).pack(pady=(self._px(14), self._px(4)))

        tk.Label(
            win,
            text=(
                f"Graph Input: {res.difficulty} Map ({res.num_regions} regions, {res.num_edges} shared borders, "
                f"{len(res.clues)} starting clues)"
            ),
            font=("Segoe UI", 10),
            fg=ACCENT_BLUE,
            bg=BG_DARK,
        ).pack(pady=(0, self._px(12)))

        table_frame = tk.Frame(
            win,
            bg=BG_PANEL,
            padx=self._px(12),
            pady=self._px(12),
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        table_frame.pack(fill="x", padx=self._px(20))
        for col in range(3):
            table_frame.columnconfigure(col, weight=1, uniform="cmp")

        headers = ["Metric", "Version 1: Backtracking", "Version 2: Branch & Bound"]
        for c, h in enumerate(headers):
            tk.Label(
                table_frame,
                text=h,
                font=("Segoe UI", 10, "bold"),
                fg=ACCENT_BLUE if c == 1 else (ACCENT_PURPLE if c == 2 else TEXT_PRIMARY),
                bg=BG_CARD,
                pady=self._px(8),
                padx=self._px(8),
            ).grid(row=0, column=c, sticky="nsew", padx=2, pady=2)

        bt = res.backtracking_stats
        bnb = res.branch_bound_stats
        bnb_status = (
            f"Optimal ({bnb.best_num_colors} colors)"
            if (bnb.solved and bnb.optimality_proven)
            else (f"Feasible ({bnb.best_num_colors} colors, limit)" if bnb.solved else "Failed")
        )
        bt_status = "Valid 4-Coloring" if bt.solved else "Failed"

        rows = [
            ("Execution Time", f"{bt.execution_time * 1000:.3f} ms", f"{bnb.execution_time * 1000:.3f} ms"),
            ("Search Nodes", f"{bt.search_nodes} recursive calls", f"{bnb.expanded_states} expanded / {bnb.generated_states} generated"),
            ("Backtracks", str(bt.backtracks), "N/A (Best-First state-space search)"),
            ("Pruned States", f"{bt.pruned_states} (FC failures: {bt.forward_checking_failures})", f"{bnb.pruned_states} (Bound: {bnb.pruned_by_bound}, Constr: {bnb.pruned_by_constraint})"),
            ("Colors Used", f"{bt.colors_used} colors", f"{bnb.best_num_colors} colors (Clique LB={bnb.clique_lower_bound})"),
            ("Solution Status", bt_status, bnb_status),
        ]

        for r_idx, (metric, v1_val, v2_val) in enumerate(rows, start=1):
            bg = BG_PANEL if r_idx % 2 == 1 else BG_CARD
            for c_idx, val in enumerate((metric, v1_val, v2_val)):
                tk.Label(
                    table_frame,
                    text=val,
                    font=("Segoe UI", 9, "bold" if c_idx == 0 else "normal"),
                    fg=TEXT_PRIMARY,
                    bg=bg,
                    pady=self._px(7),
                    padx=self._px(8),
                    anchor="w",
                    wraplength=self._px(230),
                    justify="left",
                ).grid(row=r_idx, column=c_idx, sticky="nsew", padx=2, pady=1)

        note_box = tk.Frame(
            win,
            bg=BG_PANEL,
            padx=self._px(14),
            pady=self._px(12),
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        note_box.pack(fill="both", expand=True, padx=self._px(20), pady=self._px(14))
        tk.Label(
            note_box,
            text="Why Their Objectives Differ (DAA Viva Note)",
            font=("Segoe UI", 10, "bold"),
            fg=ACCENT_AMBER,
            bg=BG_PANEL,
            anchor="w",
        ).pack(fill="x", pady=(0, self._px(4)))
        tk.Label(
            note_box,
            text=(
                "• Backtracking (MRV + Forward Checking) is a Constraint Satisfaction solver: it stops as soon as "
                "ANY valid coloring using <= 4 colors is found. A 4-color solution is valid even if a 3-coloring exists.\n"
                "• Branch and Bound is a Combinatorial Optimization solver: it minimizes the number of distinct colors "
                "(the chromatic number up to 4) using admissible clique/saturation lower bounds and incumbent pruning.\n"
                "• If a map contains a 4-clique (K4) or requires 4 colors, both use 4 colors; on 3-colorable maps, "
                "Branch and Bound can find and prove a 3-color optimum."
            ),
            font=("Segoe UI", 9),
            fg=TEXT_SECONDARY,
            bg=BG_PANEL,
            justify="left",
            wraplength=self._px(720),
            anchor="nw",
        ).pack(fill="both", expand=True)