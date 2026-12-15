"""Dark poker-room color palette, fonts, DPI setup, and card drawing helpers."""

import ctypes
import tkinter as tk
from tkinter import ttk

from poker_engine.cards import RANK_DISPLAY, SUIT_SYMBOLS

# Color palette
BG_MAIN = "#0B1117"
BG_PANEL = "#121A24"
BG_CARD = "#182230"
BG_ELEVATED = "#1F2C3D"
BORDER_SUBTLE = "#2B3B50"

FELT_GREEN = "#14532D"
FELT_LIGHT = "#166534"
FELT_RAIL = "#291D16"
FELT_GOLD_TRIM = "#926C2C"

TEXT_PRIMARY = "#F1F5F9"
TEXT_SECONDARY = "#94A3B8"
TEXT_MUTED = "#64748B"

ACCENT_GOLD = "#F59E0B"
ACCENT_BLUE = "#38BDF8"
GREEN_EV = "#22C55E"
GREEN_SOFT = "#143824"
RED_EV = "#EF4444"
RED_SOFT = "#3B181E"
AMBER_WARN = "#FBBF24"

CARD_BG = "#F8FAFC"
CARD_EMPTY_BG = "#16202C"
CARD_EMPTY_BORDER = "#334155"

FONT_FAMILY = "Microsoft JhengHei UI"
FONT_MONO = "Consolas"


def enable_windows_dpi_awareness() -> None:
    """Enable sharp Per-Monitor/System DPI scaling on Windows."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def suit_color(suit_idx: int, four_color: bool = True) -> str:
    """Return hex foreground color for a suit index (0=s, 1=h, 2=d, 3=c)."""
    if four_color:
        return {
            0: "#0F172A",  # Spade: deep slate/black
            1: "#DC2626",  # Heart: crimson red
            2: "#2563EB",  # Diamond: royal blue
            3: "#15803D",  # Club: emerald green
        }[suit_idx]
    return "#0F172A" if suit_idx in (0, 3) else "#DC2626"


def suit_badge_bg(suit_idx: int, four_color: bool = True) -> str:
    """Subtle tinted card background option for picker buttons."""
    if four_color:
        return {
            0: "#E2E8F0",
            1: "#FEE2E2",
            2: "#DBEAFE",
            3: "#DCFCE7",
        }[suit_idx]
    return "#E2E8F0" if suit_idx in (0, 3) else "#FEE2E2"


def configure_ttk_styles(root: tk.Tk) -> None:
    """Configure clean dark ttk styling."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(".", background=BG_PANEL, foreground=TEXT_PRIMARY, font=(FONT_FAMILY, 9))
    style.configure("TFrame", background=BG_PANEL)
    style.configure("Main.TFrame", background=BG_MAIN)
    style.configure("Card.TFrame", background=BG_CARD)
    style.configure("TLabel", background=BG_PANEL, foreground=TEXT_PRIMARY, font=(FONT_FAMILY, 9))
    style.configure("Muted.TLabel", background=BG_PANEL, foreground=TEXT_SECONDARY, font=(FONT_FAMILY, 9))
    style.configure("CardTitle.TLabel", background=BG_CARD, foreground=TEXT_PRIMARY, font=(FONT_FAMILY, 10, "bold"))
    style.configure("TCheckbutton", background=BG_PANEL, foreground=TEXT_PRIMARY, font=(FONT_FAMILY, 9))
    style.map("TCheckbutton", background=[("active", BG_PANEL)])

    style.configure(
        "TCombobox",
        fieldbackground=BG_ELEVATED,
        background=BG_ELEVATED,
        foreground=TEXT_PRIMARY,
        arrowcolor=TEXT_PRIMARY,
        bordercolor=BORDER_SUBTLE,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", BG_ELEVATED)],
        foreground=[("readonly", TEXT_PRIMARY)],
    )

    style.configure(
        "Dark.TNotebook",
        background=BG_PANEL,
        borderwidth=0,
        tabmargins=[2, 4, 2, 0],
    )
    style.configure(
        "Dark.TNotebook.Tab",
        background=BG_CARD,
        foreground=TEXT_SECONDARY,
        padding=[12, 6],
        font=(FONT_FAMILY, 9, "bold"),
        borderwidth=0,
    )
    style.map(
        "Dark.TNotebook.Tab",
        background=[("selected", BG_ELEVATED), ("active", BG_ELEVATED)],
        foreground=[("selected", ACCENT_GOLD), ("active", TEXT_PRIMARY)],
    )


def draw_rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    radius: float = 8,
    **kwargs,
) -> int:
    """Draw a smooth rounded rectangle polygon on a tkinter Canvas."""
    r = min(radius, (x2 - x1) / 2, (y2 - y1) / 2)
    points = [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


def draw_playing_card(
    canvas: tk.Canvas,
    cx: float,
    cy: float,
    width: float,
    height: float,
    card: int | None,
    four_color: bool = True,
    placeholder: str = "+",
    selected: bool = False,
    dimmed: bool = False,
    tag: str = "",
) -> None:
    """Draw a crisp playing card (or empty slot) centered at (cx, cy)."""
    x1 = cx - width / 2
    y1 = cy - height / 2
    x2 = cx + width / 2
    y2 = cy + height / 2
    tags = (tag,) if tag else ()

    if card is None:
        bg = "#111827" if dimmed else CARD_EMPTY_BG
        outline = ACCENT_GOLD if selected else ("#1E293B" if dimmed else CARD_EMPTY_BORDER)
        draw_rounded_rect(
            canvas, x1, y1, x2, y2, radius=7,
            fill=bg, outline=outline, width=2 if selected else 1.5, tags=tags
        )
        canvas.create_text(
            cx, cy, text=placeholder,
            fill="#334155" if dimmed else TEXT_MUTED,
            font=(FONT_FAMILY, 11, "bold"), tags=tags,
        )
        return

    rank = card >> 2
    suit = card & 3
    fg = suit_color(suit, four_color=four_color)
    r_txt = RANK_DISPLAY[rank]
    s_txt = SUIT_SYMBOLS[suit]

    # Drop shadow
    draw_rounded_rect(
        canvas, x1 + 2, y1 + 3, x2 + 2, y2 + 3, radius=7,
        fill="#060A0F", outline="", tags=tags
    )
    # Card face
    outline = ACCENT_GOLD if selected else "#CBD5E1"
    draw_rounded_rect(
        canvas, x1, y1, x2, y2, radius=7,
        fill=CARD_BG, outline=outline, width=2.5 if selected else 1.2, tags=tags
    )
    # Top-left rank & mini suit
    rank_fs = max(9, int(height * 0.20))
    suit_fs = max(13, int(height * 0.34))
    canvas.create_text(
        x1 + 6, y1 + 4, anchor="nw", text=r_txt,
        fill=fg, font=(FONT_FAMILY, rank_fs, "bold"), tags=tags,
    )
    canvas.create_text(
        cx, cy + height * 0.12, anchor="center", text=s_txt,
        fill=fg, font=(FONT_FAMILY, suit_fs), tags=tags,
    )
