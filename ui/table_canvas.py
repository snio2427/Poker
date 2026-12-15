"""Interactive 2-9 player oval cash-game poker table canvas."""

import math
import tkinter as tk
from typing import Callable, Dict, List, Optional

from poker_engine.models import PlayerSeat, Street, TableState
from poker_engine.ranges import RANGE_PRESETS

from .theme import (
    ACCENT_BLUE,
    ACCENT_GOLD,
    BG_CARD,
    BG_ELEVATED,
    BG_PANEL,
    BORDER_SUBTLE,
    FELT_GOLD_TRIM,
    FELT_GREEN,
    FELT_LIGHT,
    FELT_RAIL,
    FONT_FAMILY,
    GREEN_EV,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    draw_playing_card,
    draw_rounded_rect,
)


class PokerTableCanvas(tk.Frame):
    """Visual interactive poker table with clickable seats, board slots, and hero cards."""

    def __init__(
        self,
        parent: tk.Widget,
        on_pick_hero_card: Callable[[int], None],
        on_pick_board_card: Callable[[int], None],
        on_toggle_seat: Callable[[int], None],
        on_configure_seat: Callable[[int], None],
    ):
        super().__init__(parent, bg=BG_PANEL)
        self._on_pick_hero = on_pick_hero_card
        self._on_pick_board = on_pick_board_card
        self._on_toggle_seat = on_toggle_seat
        self._on_configure_seat = on_configure_seat

        self._state: Optional[TableState] = None
        self._four_color: bool = True

        self.canvas = tk.Canvas(
            self,
            bg=BG_MAIN_FALLBACK(),
            highlightthickness=0,
            height=330,
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self.redraw())

        hint = tk.Label(
            self,
            text="提示：點擊手牌/公牌槽位選牌｜左鍵點擊對手座位切換參與/棄牌｜右鍵點擊對手座位設定風格與 13×13 範圍",
            bg=BG_PANEL,
            fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 8),
        )
        hint.pack(fill="x", pady=(4, 0))

    def set_state(self, state: TableState, four_color: bool = True) -> None:
        self._state = state
        self._four_color = four_color
        self.redraw()

    def redraw(self) -> None:
        c = self.canvas
        c.delete("all")
        if self._state is None:
            return

        w = max(460, c.winfo_width())
        h = max(300, c.winfo_height())
        cx, cy = w / 2.0, h / 2.0 + 4

        # Table geometry
        rx = min(w * 0.37, 250)
        ry = min(h * 0.33, 118)

        # Outer rail
        c.create_oval(
            cx - rx - 18, cy - ry - 18, cx + rx + 18, cy + ry + 18,
            fill=FELT_RAIL, outline="#3F2D22", width=3,
        )
        # Main emerald felt
        c.create_oval(
            cx - rx, cy - ry, cx + rx, cy + ry,
            fill=FELT_GREEN, outline=FELT_GOLD_TRIM, width=2.5,
        )
        # Inner betting ring
        c.create_oval(
            cx - rx * 0.78, cy - ry * 0.72, cx + rx * 0.78, cy + ry * 0.72,
            fill=FELT_LIGHT, outline="#22864B", width=1.2,
        )

        # Pot & SPR badge in upper-center of felt
        pot_text = f"底池 {self._state.pot_bb:.1f} BB (${self._state.pot_bb * self._state.bb_amount:.1f})"
        if self._state.to_call_bb > 0:
            pot_text += f"   |   需跟注 {self._state.to_call_bb:.1f} BB"
        draw_rounded_rect(
            c, cx - 138, cy - 68, cx + 138, cy - 44, radius=10,
            fill="#0A2817", outline=FELT_GOLD_TRIM, width=1.2
        )
        c.create_text(
            cx, cy - 56, text=pot_text,
            fill=ACCENT_GOLD, font=(FONT_FAMILY, 9, "bold")
        )

        # 5 Community Card slots in center of table
        board_w, board_h = 44, 60
        gap = 8
        total_bw = 5 * board_w + 4 * gap
        start_bx = cx - total_bw / 2 + board_w / 2
        active_slots = self._state.street.board_size

        for idx in range(5):
            bx = start_bx + idx * (board_w + gap)
            by = cy - 4
            card = self._state.board_cards[idx] if idx < len(self._state.board_cards) else None
            dimmed = idx >= active_slots
            tag = f"board_slot_{idx}"
            ph = ["F1", "F2", "F3", "T", "R"][idx]
            draw_playing_card(
                c, bx, by, board_w, board_h, card,
                four_color=self._four_color,
                placeholder=ph,
                dimmed=dimmed,
                tag=tag,
            )
            if not dimmed:
                c.tag_bind(tag, "<Button-1>", lambda _e, i=idx: self._on_pick_board(i))

        # Hero cards displayed prominently at bottom-center inside rail
        hero_w, hero_h = 48, 66
        hx_left = cx - 28
        hx_right = cx + 28
        hy = cy + ry - 8
        for idx, hx in enumerate((hx_left, hx_right)):
            card = self._state.hero_cards[idx] if idx < len(self._state.hero_cards) else None
            tag = f"hero_slot_{idx}"
            draw_playing_card(
                c, hx, hy, hero_w, hero_h, card,
                four_color=self._four_color,
                placeholder=f"H{idx+1}",
                selected=(card is None),
                tag=tag,
            )
            c.tag_bind(tag, "<Button-1>", lambda _e, i=idx: self._on_pick_hero(i))

        # Arrange seats symmetrically around ellipse with Hero fixed at bottom (angle = pi/2)
        seats = self._state.seats
        n = len(seats)
        if n == 0:
            return
        hero_idx = self._state.hero_seat_index
        seat_rx = rx + 62
        seat_ry = ry + 34

        for offset in range(n):
            s_idx = (hero_idx + offset) % n
            seat = seats[s_idx]
            angle = math.pi / 2 + (2 * math.pi * offset / n)
            sx = cx + seat_rx * math.cos(angle)
            sy = cy + seat_ry * math.sin(angle)
            # Keep seats inside canvas padding
            sx = max(62, min(w - 62, sx))
            sy = max(30, min(h - 32, sy))

            if seat.is_hero:
                # Hero badge placed slightly below hero cards
                self._draw_seat_pill(c, sx, min(h - 24, hy + 52), seat, is_hero=True)
            else:
                self._draw_seat_pill(c, sx, sy, seat, is_hero=False)

    def _draw_seat_pill(
        self, c: tk.Canvas, sx: float, sy: float, seat: PlayerSeat, is_hero: bool
    ) -> None:
        tag = f"seat_{seat.seat_index}"
        pw, ph = 108, 42
        if is_hero:
            bg = "#1E293B"
            outline = ACCENT_GOLD
            title_col = ACCENT_GOLD
            sub = f"Hero｜{seat.stack_bb:.0f} BB"
        elif seat.is_active:
            bg = BG_ELEVATED
            outline = ACCENT_BLUE if seat.custom_range else GREEN_EV
            title_col = TEXT_PRIMARY
            arch_short = "自訂" if seat.custom_range else seat.archetype
            sub = f"{arch_short}｜{seat.stack_bb:.0f} BB"
        else:
            bg = "#0F172A"
            outline = "#1E293B"
            title_col = TEXT_MUTED
            sub = "已棄牌 (Fold)"

        draw_rounded_rect(
            c, sx - pw / 2, sy - ph / 2, sx + pw / 2, sy + ph / 2,
            radius=9, fill=bg, outline=outline, width=2 if is_hero else 1.5, tags=tag
        )
        c.create_text(
            sx, sy - 8,
            text=f"{seat.position}" + (" ★" if is_hero else ""),
            fill=title_col,
            font=(FONT_FAMILY, 9, "bold"),
            tags=tag,
        )
        c.create_text(
            sx, sy + 9,
            text=sub,
            fill=TEXT_SECONDARY if seat.is_active or is_hero else TEXT_MUTED,
            font=(FONT_FAMILY, 8),
            tags=tag,
        )

        # Dealer button marker on BTN or BTN/SB
        if seat.position in ("BTN", "BTN/SB"):
            dx = sx + pw / 2 - 4
            dy = sy - ph / 2 + 2
            c.create_oval(dx - 9, dy - 9, dx + 9, dy + 9, fill=ACCENT_GOLD, outline="#78350F", width=1, tags=tag)
            c.create_text(dx, dy, text="D", fill="#0F172A", font=(FONT_FAMILY, 8, "bold"), tags=tag)

        if not is_hero:
            c.tag_bind(tag, "<Button-1>", lambda _e, idx=seat.seat_index: self._on_toggle_seat(idx))
            c.tag_bind(tag, "<Button-3>", lambda _e, idx=seat.seat_index: self._on_configure_seat(idx))


def BG_MAIN_FALLBACK() -> str:
    return "#0D131B"
