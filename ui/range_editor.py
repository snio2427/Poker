"""Interactive 13x13 starting hand range matrix editor dialog."""

import tkinter as tk
from typing import Callable, Dict, Iterable, Set, Tuple

from poker_engine.ranges import (
    CANONICAL_HANDS,
    RANGE_PRESETS,
    canonical_hand_name,
    combo_count_for_hand,
    top_percent_matrix,
)

from .theme import (
    ACCENT_BLUE,
    ACCENT_GOLD,
    BG_CARD,
    BG_ELEVATED,
    BG_PANEL,
    BORDER_SUBTLE,
    FONT_FAMILY,
    GREEN_EV,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


class RangeEditorDialog(tk.Toplevel):
    """13x13 grid editor for customizing an opponent's starting hand range."""

    def __init__(
        self,
        parent: tk.Widget,
        title: str,
        initial_hands: Iterable[str],
        on_apply: Callable[[Tuple[str, ...]], None],
    ):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=BG_PANEL)
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self.grab_set()

        self._on_apply = on_apply
        self._selected: Set[str] = set(initial_hands)
        self._buttons: Dict[str, tk.Button] = {}
        self._drag_mode: bool | None = None

        # Top preset bar
        top = tk.Frame(self, bg=BG_PANEL, padx=12, pady=10)
        top.pack(fill="x")
        tk.Label(
            top,
            text=title,
            bg=BG_PANEL,
            fg=ACCENT_GOLD,
            font=(FONT_FAMILY, 11, "bold"),
        ).pack(side="left")

        self._stats_var = tk.StringVar()
        tk.Label(
            top,
            textvariable=self._stats_var,
            bg=BG_PANEL,
            fg=ACCENT_BLUE,
            font=(FONT_FAMILY, 10, "bold"),
        ).pack(side="right")

        # Preset buttons row
        presets_bar = tk.Frame(self, bg=BG_PANEL, padx=12)
        presets_bar.pack(fill="x", pady=(0, 6))
        for key in ("NIT", "TAG", "LAG", "FISH", "THREE_BET", "ANY"):
            preset = RANGE_PRESETS[key]
            tk.Button(
                presets_bar,
                text=preset.name_zh.split(" ")[0],
                bg=BG_ELEVATED,
                fg=TEXT_PRIMARY,
                relief="flat",
                padx=8,
                pady=3,
                cursor="hand2",
                font=(FONT_FAMILY, 8, "bold"),
                command=lambda k=key: self._apply_preset(k),
            ).pack(side="left", padx=2)

        tk.Button(
            presets_bar,
            text="全清",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            relief="flat",
            padx=8,
            pady=3,
            cursor="hand2",
            font=(FONT_FAMILY, 8),
            command=self._clear_all,
        ).pack(side="right", padx=2)

        # Top X% Slider
        slider_bar = tk.Frame(self, bg=BG_CARD, padx=12, pady=6)
        slider_bar.pack(fill="x", padx=12, pady=(0, 8))
        tk.Label(
            slider_bar,
            text="依牌力選取前 Top % 手牌：",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 9),
        ).pack(side="left")
        self._pct_var = tk.DoubleVar(value=18.0)
        scale = tk.Scale(
            slider_bar,
            from_=0,
            to=100,
            orient="horizontal",
            variable=self._pct_var,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            highlightthickness=0,
            troughcolor=BG_ELEVATED,
            activebackground=ACCENT_GOLD,
            length=260,
            command=self._on_slider_change,
        )
        scale.pack(side="left", padx=8)

        # 13x13 Matrix
        grid = tk.Frame(
            self,
            bg=BG_CARD,
            padx=8,
            pady=8,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
        )
        grid.pack(padx=12, pady=(0, 8))

        for r in range(13):
            for c in range(13):
                h_name = canonical_hand_name(r, c)
                btn = tk.Button(
                    grid,
                    text=h_name,
                    width=4,
                    height=1,
                    relief="flat",
                    cursor="hand2",
                    font=(FONT_FAMILY, 8, "bold"),
                    command=lambda h=h_name: self._toggle_hand(h),
                )
                btn.grid(row=r, column=c, padx=1, pady=1)
                self._buttons[h_name] = btn

        # Footer
        footer = tk.Frame(self, bg=BG_PANEL, padx=12, pady=10)
        footer.pack(fill="x")
        tk.Label(
            footer,
            text="對角線=對子｜右上=同花(s)｜左下=雜色(o)",
            bg=BG_PANEL,
            fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 8),
        ).pack(side="left")

        tk.Button(
            footer,
            text="套用此範圍",
            bg=GREEN_EV,
            fg="#052E16",
            relief="flat",
            padx=14,
            pady=5,
            cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
            command=self._confirm,
        ).pack(side="right")

        tk.Button(
            footer,
            text="取消",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            relief="flat",
            padx=10,
            pady=5,
            cursor="hand2",
            font=(FONT_FAMILY, 9),
            command=self.destroy,
        ).pack(side="right", padx=8)

        self.bind("<Escape>", lambda _e: self.destroy())
        self._refresh_grid()
        self._center_on_parent(parent)

    def _toggle_hand(self, hand: str) -> None:
        if hand in self._selected:
            self._selected.discard(hand)
        else:
            self._selected.add(hand)
        self._refresh_grid()

    def _apply_preset(self, key: str) -> None:
        self._selected = set(RANGE_PRESETS[key].hands)
        self._refresh_grid()

    def _clear_all(self) -> None:
        self._selected.clear()
        self._refresh_grid()

    def _on_slider_change(self, val: str) -> None:
        pct = float(val)
        self._selected = set(top_percent_matrix(pct))
        self._refresh_grid()

    def _refresh_grid(self) -> None:
        combos = sum(combo_count_for_hand(h) for h in self._selected)
        pct = (combos / 1326.0) * 100.0
        self._stats_var.set(f"{combos} / 1326 組合 ({pct:.1f}%)")

        for h in CANONICAL_HANDS:
            btn = self._buttons[h]
            if h in self._selected:
                if len(h) == 2:
                    bg = "#D97706"  # Pocket pairs amber
                elif h.endswith("s"):
                    bg = "#0284C7"  # Suited sky blue
                else:
                    bg = "#16A34A"  # Offsuit emerald
                btn.configure(bg=bg, fg="white")
            else:
                btn.configure(bg=BG_ELEVATED, fg=TEXT_SECONDARY)

    def _confirm(self) -> None:
        ordered = tuple(h for h in CANONICAL_HANDS if h in self._selected)
        self._on_apply(ordered)
        self.destroy()

    def _center_on_parent(self, parent: tk.Widget) -> None:
        self.update_idletasks()
        top = parent.winfo_toplevel()
        px = top.winfo_rootx() + (top.winfo_width() - self.winfo_width()) // 2
        py = top.winfo_rooty() + (top.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(20, px)}+{max(20, py)}")
