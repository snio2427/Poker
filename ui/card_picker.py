"""Visual 52-card selector popup dialog."""

import random
import tkinter as tk
from typing import Callable, Optional, Set

from poker_engine.cards import ALL_CARDS, RANK_DISPLAY, SUIT_SYMBOLS

from .theme import (
    ACCENT_BLUE,
    ACCENT_GOLD,
    BG_CARD,
    BG_ELEVATED,
    BG_PANEL,
    BORDER_SUBTLE,
    FONT_FAMILY,
    RED_EV,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    suit_badge_bg,
    suit_color,
)


class CardPickerDialog(tk.Toplevel):
    """Modal 4x13 grid picker for selecting a single card without duplicates."""

    def __init__(
        self,
        parent: tk.Widget,
        title: str,
        used_cards: Set[int],
        current_card: Optional[int],
        four_color: bool,
        on_select: Callable[[Optional[int]], None],
    ):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=BG_PANEL)
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self.grab_set()

        self._on_select = on_select
        self._used = set(used_cards)
        if current_card is not None:
            self._used.discard(current_card)

        header = tk.Frame(self, bg=BG_PANEL, padx=14, pady=10)
        header.pack(fill="x")
        tk.Label(
            header,
            text=title,
            bg=BG_PANEL,
            fg=ACCENT_GOLD,
            font=(FONT_FAMILY, 11, "bold"),
        ).pack(side="left")
        tk.Label(
            header,
            text="（灰色為場上已使用牌張）",
            bg=BG_PANEL,
            fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 9),
        ).pack(side="left", padx=8)

        grid = tk.Frame(self, bg=BG_CARD, padx=10, pady=10, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        grid.pack(padx=12, pady=(0, 8))

        # Ranks ordered A -> 2 left to right
        ranks_desc = list(range(12, -1, -1))
        for row_idx, suit in enumerate((0, 1, 2, 3)):
            tk.Label(
                grid,
                text=SUIT_SYMBOLS[suit],
                bg=BG_CARD,
                fg=ACCENT_GOLD if suit == 0 and four_color else suit_color(suit, four_color),
                font=(FONT_FAMILY, 13, "bold"),
                width=2,
            ).grid(row=row_idx, column=0, padx=(0, 6), pady=3)

            for col_idx, rank in enumerate(ranks_desc):
                card = (rank << 2) | suit
                is_used = card in self._used
                is_current = card == current_card
                r_txt = RANK_DISPLAY[rank]
                s_txt = SUIT_SYMBOLS[suit]

                if is_used:
                    btn = tk.Button(
                        grid,
                        text=f"{r_txt}\n{s_txt}",
                        width=3,
                        height=2,
                        bg="#1E293B",
                        fg=TEXT_MUTED,
                        state="disabled",
                        relief="flat",
                        font=(FONT_FAMILY, 9),
                    )
                else:
                    bg_col = ACCENT_GOLD if is_current else suit_badge_bg(suit, four_color)
                    fg_col = suit_color(suit, four_color)
                    btn = tk.Button(
                        grid,
                        text=f"{r_txt}\n{s_txt}",
                        width=3,
                        height=2,
                        bg=bg_col,
                        fg=fg_col,
                        activebackground=ACCENT_BLUE,
                        relief="raised" if is_current else "flat",
                        bd=2 if is_current else 0,
                        cursor="hand2",
                        font=(FONT_FAMILY, 9, "bold"),
                        command=lambda c=card: self._pick(c),
                    )
                btn.grid(row=row_idx, column=col_idx + 1, padx=2, pady=2)

        footer = tk.Frame(self, bg=BG_PANEL, padx=12, pady=8)
        footer.pack(fill="x")

        tk.Button(
            footer,
            text="清除此張牌",
            bg=RED_EV,
            fg="white",
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
            command=lambda: self._pick(None),
        ).pack(side="left")

        tk.Button(
            footer,
            text="隨機抽一張",
            bg=BG_ELEVATED,
            fg=TEXT_PRIMARY,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 9),
            command=self._pick_random,
        ).pack(side="left", padx=8)

        tk.Button(
            footer,
            text="取消",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 9),
            command=self.destroy,
        ).pack(side="right")

        self.bind("<Escape>", lambda _e: self.destroy())
        self._center_on_parent(parent)

    def _pick(self, card: Optional[int]) -> None:
        self._on_select(card)
        self.destroy()

    def _pick_random(self) -> None:
        avail = [c for c in ALL_CARDS if c not in self._used]
        if avail:
            self._pick(random.choice(avail))

    def _center_on_parent(self, parent: tk.Widget) -> None:
        self.update_idletasks()
        top = parent.winfo_toplevel()
        px = top.winfo_rootx() + (top.winfo_width() - self.winfo_width()) // 2
        py = top.winfo_rooty() + (top.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(20, px)}+{max(20, py)}")
