"""Main Windows desktop application window for Texas Hold'em Poker EV & Tree Assistant."""

import os
import queue
import random
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Dict, List, Optional, Tuple

import numpy as np

from poker_engine import (
    ALL_CARDS,
    HAND_CATEGORY_NAMES_ZH,
    RANGE_PRESETS,
    AnalysisReport,
    HandCategory,
    PlayerSeat,
    Street,
    TableState,
    analyze_table,
    card_to_pretty,
    parse_cards,
    preset_range_matrix,
)
from poker_engine.models import POSITIONS_BY_COUNT
from poker_engine.ranges import combo_count_for_hand
from screen_reader import (
    HotKeyWatcher,
    ReaderProfile,
    SLOT_KEYS,
    TemplateMatcher,
    capture_region,
)

from .calibration_dialog import CalibrationDialog
from .card_picker import CardPickerDialog
from .range_editor import RangeEditorDialog
from .table_canvas import PokerTableCanvas
from .theme import (
    ACCENT_BLUE,
    ACCENT_GOLD,
    AMBER_WARN,
    BG_CARD,
    BG_ELEVATED,
    BG_MAIN,
    BG_PANEL,
    BORDER_SUBTLE,
    FONT_FAMILY,
    GREEN_EV,
    GREEN_SOFT,
    RED_EV,
    RED_SOFT,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    configure_ttk_styles,
    enable_windows_dpi_awareness,
    suit_color,
)
from .tree_canvas import TreeCanvas

SCENARIOS: Dict[str, dict] = {
    "Flop 同花聽牌+兩高張 (AsKs on Qs7s2d)": {
        "num_players": 6,
        "hero_pos": "BTN",
        "street": Street.FLOP,
        "hero": "As Ks",
        "board": "Qs 7s 2d",
        "pot_bb": 12.0,
        "to_call_bb": 4.0,
        "hero_stack_bb": 96.0,
        "villain_pos": "CO",
        "villain_arch": "TAG",
    },
    "Turn 頂對面對半池下注 (AhQd on Qh9c4s2d)": {
        "num_players": 6,
        "hero_pos": "CO",
        "street": Street.TURN,
        "hero": "Ah Qd",
        "board": "Qh 9c 4s 2d",
        "pot_bb": 18.0,
        "to_call_bb": 9.0,
        "hero_stack_bb": 85.0,
        "villain_pos": "BTN",
        "villain_arch": "LAG",
    },
    "Preflop AKs 面對 3-Bet 決策": {
        "num_players": 6,
        "hero_pos": "HJ",
        "street": Street.PREFLOP,
        "hero": "As Ks",
        "board": "",
        "pot_bb": 13.5,
        "to_call_bb": 7.5,
        "hero_stack_bb": 97.0,
        "villain_pos": "BTN",
        "villain_arch": "THREE_BET",
    },
    "River 抓詐唬兩難 (KsKh on Ad8c5s3h2d)": {
        "num_players": 2,
        "hero_pos": "BB",
        "street": Street.RIVER,
        "hero": "Ks Kh",
        "board": "Ad 8c 5s 3h 2d",
        "pot_bb": 36.0,
        "to_call_bb": 24.0,
        "hero_stack_bb": 64.0,
        "villain_pos": "BTN/SB",
        "villain_arch": "LAG",
    },
    "Flop 暗三條對抗潮濕牌面 (7s7c on 9s8s7d)": {
        "num_players": 6,
        "hero_pos": "BB",
        "street": Street.FLOP,
        "hero": "7s 7c",
        "board": "9s 8s 7d",
        "pot_bb": 15.0,
        "to_call_bb": 0.0,
        "hero_stack_bb": 92.0,
        "villain_pos": "CO",
        "villain_arch": "TAG",
    },
}


class PokerAssistantApp:
    """Main desktop GUI controller."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("德州撲克 EV 決策與後續勝率樹輔助 APP")
        self.root.geometry("1420x880")
        self.root.minsize(1160, 740)
        self.root.configure(bg=BG_MAIN)
        configure_ttk_styles(self.root)

        # State variables
        self.state = TableState()
        self._hero_slots: List[Optional[int]] = [None, None]
        self._board_slots: List[Optional[int]] = [None, None, None, None, None]
        self._four_color_var = tk.BooleanVar(value=True)
        self._implied_var = tk.BooleanVar(value=True)
        self._auto_fold_var = tk.BooleanVar(value=True)
        self._fold_slider_var = tk.DoubleVar(value=48.0)

        self._num_players_var = tk.IntVar(value=6)
        self._hero_pos_var = tk.StringVar(value="BTN")
        self._bb_amount_var = tk.StringVar(value="1.0")
        self._rake_pct_var = tk.StringVar(value="5.0")
        self._pot_var = tk.StringVar(value="12.0")
        self._to_call_var = tk.StringVar(value="4.0")
        self._stack_var = tk.StringVar(value="96.0")
        self._primary_arch_var = tk.StringVar(value="TAG")
        self._scenario_var = tk.StringVar(value=next(iter(SCENARIOS)))
        self._status_var = tk.StringVar(value="就緒")

        self._calc_seq = 0
        self._cancel_event: Optional[threading.Event] = None
        self._last_report: Optional[AnalysisReport] = None
        self._result_queue: queue.Queue = queue.Queue()

        # Screen reader & calibration state
        self._profiles_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "profiles"
        )
        self._reader_profile = ReaderProfile.load(self._profiles_dir, "default")
        self._hotkey_watcher = HotKeyWatcher(self._reader_profile.hotkey)
        self._hotkey_enabled_var = tk.BooleanVar(value=bool(self._reader_profile.regions))
        self._auto_scan_var = tk.BooleanVar(value=False)
        self._reader_status_var = tk.StringVar(value=self._format_reader_status())
        self._last_scan_signature: Optional[Tuple[Optional[int], ...]] = None
        self._scan_tick_counter = 0

        self._build_layout()
        self._load_scenario(self._scenario_var.get())
        self.root.after(40, self._poll_result_queue)
        self.root.after(90, self._poll_screen_reader)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        self._build_top_bar()

        body = tk.Frame(self.root, bg=BG_MAIN, padx=10, pady=8)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=5, minsize=560)
        body.columnconfigure(1, weight=7, minsize=560)
        body.rowconfigure(0, weight=1)

        # Left column: Table + Controls
        left = tk.Frame(body, bg=BG_PANEL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self._build_left_column(left)

        # Right column: Recommendation + EV bars + Notebook (Tree / Outs / Range)
        right = tk.Frame(body, bg=BG_PANEL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        right.grid(row=0, column=1, sticky="nsew")
        self._build_right_column(right)

        # Status bar
        status_bar = tk.Frame(self.root, bg="#080D12", padx=12, pady=4)
        status_bar.pack(fill="x", side="bottom")
        tk.Label(
            status_bar, textvariable=self._status_var,
            bg="#080D12", fg=TEXT_SECONDARY, font=(FONT_FAMILY, 8)
        ).pack(side="left")
        tk.Label(
            status_bar,
            text="現金桌 Cash Game 模式｜支援 2～9 人｜位元遮罩高速評估引擎",
            bg="#080D12", fg=TEXT_MUTED, font=(FONT_FAMILY, 8)
        ).pack(side="right")

    def _build_top_bar(self) -> None:
        bar = tk.Frame(self.root, bg=BG_CARD, padx=12, pady=8, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        bar.pack(fill="x")

        tk.Label(
            bar, text="♠ 德州撲克 EV & 勝率樹助手",
            bg=BG_CARD, fg=ACCENT_GOLD, font=(FONT_FAMILY, 12, "bold")
        ).pack(side="left", padx=(0, 14))

        # Scenario preset selector
        tk.Label(bar, text="實戰範本:", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9)).pack(side="left")
        scen_cb = ttk.Combobox(
            bar, textvariable=self._scenario_var,
            values=list(SCENARIOS.keys()), state="readonly", width=33
        )
        scen_cb.pack(side="left", padx=(4, 10))
        scen_cb.bind("<<ComboboxSelected>>", lambda _e: self._load_scenario(self._scenario_var.get()))

        # Table size & Hero position
        tk.Label(bar, text="人數:", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9)).pack(side="left")
        num_cb = ttk.Combobox(
            bar, textvariable=self._num_players_var,
            values=[2, 3, 4, 5, 6, 7, 8, 9], state="readonly", width=3
        )
        num_cb.pack(side="left", padx=(3, 8))
        num_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_table_size_changed())

        tk.Label(bar, text="Hero位置:", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9)).pack(side="left")
        self._pos_cb = ttk.Combobox(
            bar, textvariable=self._hero_pos_var,
            values=list(POSITIONS_BY_COUNT[6]), state="readonly", width=7
        )
        self._pos_cb.pack(side="left", padx=(3, 10))
        self._pos_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_hero_pos_changed())

        tk.Label(bar, text="BB($):", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9)).pack(side="left")
        tk.Entry(
            bar, textvariable=self._bb_amount_var, width=5,
            bg=BG_ELEVATED, fg=TEXT_PRIMARY, insertbackground=TEXT_PRIMARY, relief="flat"
        ).pack(side="left", padx=(3, 8))

        tk.Label(bar, text="抽水%:", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9)).pack(side="left")
        tk.Entry(
            bar, textvariable=self._rake_pct_var, width=4,
            bg=BG_ELEVATED, fg=TEXT_PRIMARY, insertbackground=TEXT_PRIMARY, relief="flat"
        ).pack(side="left", padx=(3, 10))

        ttk.Checkbutton(
            bar, text="四色牌面", variable=self._four_color_var,
            command=self._refresh_table_canvas
        ).pack(side="left", padx=4)

        tk.Button(
            bar, text="清空重設", bg=BG_ELEVATED, fg=TEXT_PRIMARY,
            relief="flat", padx=8, pady=3, cursor="hand2", font=(FONT_FAMILY, 8),
            command=self._reset_hand,
        ).pack(side="right", padx=2)

        tk.Button(
            bar, text="隨機發牌", bg=ACCENT_BLUE, fg="#0F172A",
            relief="flat", padx=8, pady=3, cursor="hand2", font=(FONT_FAMILY, 8, "bold"),
            command=self._deal_random_hand,
        ).pack(side="right", padx=4)

    def _build_left_column(self, parent: tk.Frame) -> None:
        # Screen Reader quick toolbar
        sr_bar = tk.Frame(
            parent, bg=BG_CARD, padx=10, pady=6,
            highlightbackground=BORDER_SUBTLE, highlightthickness=1
        )
        sr_bar.pack(fill="x", padx=8, pady=(8, 0))

        tk.Button(
            sr_bar, text="📷 螢幕讀牌校準", bg=BG_ELEVATED, fg=ACCENT_BLUE,
            relief="flat", padx=9, pady=3, cursor="hand2", font=(FONT_FAMILY, 8, "bold"),
            command=self._open_calibration_dialog,
        ).pack(side="left")

        self._read_now_btn = tk.Button(
            sr_bar,
            text=f"⚡ 立即讀牌 ({self._reader_profile.hotkey})",
            bg=ACCENT_GOLD, fg="#0F172A", relief="flat", padx=9, pady=3,
            cursor="hand2", font=(FONT_FAMILY, 8, "bold"),
            command=lambda: self._read_screen_cards(manual=True),
        )
        self._read_now_btn.pack(side="left", padx=6)

        ttk.Checkbutton(
            sr_bar, text="全域快捷鍵", variable=self._hotkey_enabled_var
        ).pack(side="left", padx=4)
        ttk.Checkbutton(
            sr_bar, text="自動掃描", variable=self._auto_scan_var
        ).pack(side="left", padx=4)

        tk.Label(
            sr_bar, textvariable=self._reader_status_var,
            bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 8)
        ).pack(side="right")

        self.table_canvas = PokerTableCanvas(
            parent,
            on_pick_hero_card=self._pick_hero_card,
            on_pick_board_card=self._pick_board_card,
            on_toggle_seat=self._toggle_seat_active,
            on_configure_seat=self._open_seat_menu,
        )
        self.table_canvas.pack(fill="both", expand=True, padx=8, pady=6)

        # Controls card
        ctrl = tk.Frame(parent, bg=BG_CARD, padx=12, pady=10, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        ctrl.pack(fill="x", padx=8, pady=(0, 8))

        # Row 1: Street buttons
        st_row = tk.Frame(ctrl, bg=BG_CARD)
        st_row.pack(fill="x", pady=(0, 8))
        tk.Label(st_row, text="當前街道：", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9, "bold")).pack(side="left")
        self._street_btns: Dict[Street, tk.Button] = {}
        for st in Street:
            btn = tk.Button(
                st_row, text=st.value, relief="flat", padx=12, pady=3, cursor="hand2",
                font=(FONT_FAMILY, 9, "bold"),
                command=lambda s=st: self._set_street(s),
            )
            btn.pack(side="left", padx=3)
            self._street_btns[st] = btn

        # Row 2: Pot / To Call / Effective Stack
        num_row = tk.Frame(ctrl, bg=BG_CARD)
        num_row.pack(fill="x", pady=4)

        for lbl, var in (
            ("當前底池 (BB):", self._pot_var),
            ("面對下注 To Call (BB):", self._to_call_var),
            ("有效籌碼 (BB):", self._stack_var),
        ):
            box = tk.Frame(num_row, bg=BG_CARD)
            box.pack(side="left", expand=True, fill="x", padx=4)
            tk.Label(box, text=lbl, bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 8)).pack(anchor="w")
            e = tk.Entry(
                box, textvariable=var, bg=BG_ELEVATED, fg=TEXT_PRIMARY,
                insertbackground=TEXT_PRIMARY, relief="flat", font=(FONT_FAMILY, 10, "bold")
            )
            e.pack(fill="x", pady=(2, 0), ipady=3)
            e.bind("<Return>", lambda _e: self._trigger_analysis())

        # Quick bet fill buttons for To Call
        q_row = tk.Frame(ctrl, bg=BG_CARD)
        q_row.pack(fill="x", pady=(4, 6))
        tk.Label(q_row, text="快速填入面對下注：", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 8)).pack(side="left")
        for label, frac in (("無人下注 (0)", 0.0), ("33% 池", 0.33), ("50% 池", 0.50), ("75% 池", 0.75), ("100% 滿池", 1.0)):
            tk.Button(
                q_row, text=label, bg=BG_ELEVATED, fg=TEXT_PRIMARY,
                relief="flat", padx=7, pady=2, cursor="hand2", font=(FONT_FAMILY, 8),
                command=lambda f=frac: self._quick_fill_to_call(f),
            ).pack(side="left", padx=2)

        # Row 3: Primary Villain Range & Archetype
        v_row = tk.Frame(ctrl, bg=BG_CARD)
        v_row.pack(fill="x", pady=4)
        tk.Label(v_row, text="主要對手風格：", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9)).pack(side="left")
        arch_vals = [f"{k} - {v.name_zh}" for k, v in RANGE_PRESETS.items()]
        self._arch_cb = ttk.Combobox(v_row, values=arch_vals, state="readonly", width=26)
        self._arch_cb.pack(side="left", padx=4)
        self._arch_cb.bind("<<ComboboxSelected>>", self._on_primary_arch_selected)

        tk.Button(
            v_row, text="編輯 13×13 對手範圍", bg=BG_ELEVATED, fg=ACCENT_BLUE,
            relief="flat", padx=10, pady=3, cursor="hand2", font=(FONT_FAMILY, 8, "bold"),
            command=self._edit_primary_villain_range,
        ).pack(side="left", padx=6)

        # Row 4: Fold Equity override & Implied Odds
        fe_row = tk.Frame(ctrl, bg=BG_CARD)
        fe_row.pack(fill="x", pady=(4, 6))
        ttk.Checkbutton(
            fe_row, text="自動推算對手棄牌率", variable=self._auto_fold_var,
            command=self._on_fold_mode_changed
        ).pack(side="left")

        self._fold_scale = tk.Scale(
            fe_row, from_=0, to=90, orient="horizontal", variable=self._fold_slider_var,
            bg=BG_CARD, fg=TEXT_PRIMARY, highlightthickness=0, troughcolor=BG_ELEVATED,
            activebackground=ACCENT_GOLD, length=150, showvalue=True,
            command=lambda _v: self._on_fold_slider_moved(),
        )
        self._fold_scale.pack(side="left", padx=8)
        tk.Label(fe_row, text="%", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 8)).pack(side="left")

        ttk.Checkbutton(
            fe_row, text="含位置與隱含賠率", variable=self._implied_var,
            command=self._trigger_analysis
        ).pack(side="right")

        # Analyze CTA Button
        tk.Button(
            ctrl, text="⚡ 立即計算最佳 EV 與後續勝率樹",
            bg=GREEN_EV, fg="#052E16", activebackground="#16A34A",
            relief="flat", pady=8, cursor="hand2", font=(FONT_FAMILY, 11, "bold"),
            command=self._trigger_analysis,
        ).pack(fill="x", pady=(4, 0))

    def _build_right_column(self, parent: tk.Frame) -> None:
        # 1. Best Play Hero Banner
        banner = tk.Frame(parent, bg=BG_CARD, padx=14, pady=10, highlightbackground=ACCENT_GOLD, highlightthickness=1.5)
        banner.pack(fill="x", padx=8, pady=(8, 6))

        top_b = tk.Frame(banner, bg=BG_CARD)
        top_b.pack(fill="x")
        tk.Label(top_b, text="最佳期望值打法推薦", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9, "bold")).pack(side="left")
        self._method_lbl = tk.Label(top_b, text="", bg=BG_CARD, fg=ACCENT_BLUE, font=(FONT_FAMILY, 8))
        self._method_lbl.pack(side="right")

        mid_b = tk.Frame(banner, bg=BG_CARD)
        mid_b.pack(fill="x", pady=(4, 4))
        self._best_action_lbl = tk.Label(
            mid_b, text="等待輸入牌局...", bg=BG_CARD, fg=GREEN_EV, font=(FONT_FAMILY, 16, "bold")
        )
        self._best_action_lbl.pack(side="left")
        self._best_ev_lbl = tk.Label(
            mid_b, text="", bg=GREEN_SOFT, fg=GREEN_EV, padx=10, pady=3, font=(FONT_FAMILY, 11, "bold")
        )
        self._best_ev_lbl.pack(side="right")

        # Metrics strip
        metrics = tk.Frame(banner, bg=BG_ELEVATED, padx=8, pady=6)
        metrics.pack(fill="x", pady=(2, 6))
        self._metric_vars: Dict[str, tk.StringVar] = {}
        for key, label in (
            ("eq", "Hero 勝率"),
            ("odds", "底池賠率門檻"),
            ("outs", "Outs 補牌"),
            ("spr", "SPR 籌碼比"),
            ("mdf", "MDF 防守率"),
        ):
            cell = tk.Frame(metrics, bg=BG_ELEVATED)
            cell.pack(side="left", expand=True, fill="x")
            tk.Label(cell, text=label, bg=BG_ELEVATED, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 8)).pack()
            v = tk.StringVar(value="--")
            self._metric_vars[key] = v
            tk.Label(cell, textvariable=v, bg=BG_ELEVATED, fg=TEXT_PRIMARY, font=(FONT_FAMILY, 10, "bold")).pack()

        self._summary_lbl = tk.Label(
            banner, text="", bg=BG_CARD, fg=TEXT_PRIMARY,
            justify="left", wraplength=680, anchor="w", font=(FONT_FAMILY, 9)
        )
        self._summary_lbl.pack(fill="x")

        # 2. Action EV Comparison Canvas/Panel
        ev_card = tk.Frame(parent, bg=BG_CARD, padx=10, pady=8, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        ev_card.pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(
            ev_card, text="各動作期望值 (EV) 比較",
            bg=BG_CARD, fg=ACCENT_GOLD, font=(FONT_FAMILY, 9, "bold")
        ).pack(anchor="w", pady=(0, 4))
        self._ev_canvas = tk.Canvas(ev_card, bg=BG_CARD, highlightthickness=0, height=138)
        self._ev_canvas.pack(fill="x")
        self._ev_canvas.bind("<Configure>", lambda _e: self._draw_ev_bars())

        # 3. Tabbed Deep Analysis (Win % Tree / Outs & Hand Dist / Opponent Range)
        nb = ttk.Notebook(parent, style="Dark.TNotebook")
        nb.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # Tab 1: Subsequent Win % Tree
        tab_tree = tk.Frame(nb, bg=BG_PANEL)
        nb.add(tab_tree, text="  後續勝率樹 (Win % Tree)  ")
        self.tree_canvas = TreeCanvas(tab_tree)
        self.tree_canvas.pack(fill="both", expand=True)

        # Tab 2: Outs & Hand Category Distribution
        tab_outs = tk.Frame(nb, bg=BG_PANEL, padx=10, pady=8)
        nb.add(tab_outs, text="  補牌 Outs 與牌型機率  ")
        self._build_outs_tab(tab_outs)

        # Tab 3: Opponent Range & Action Detail
        tab_range = tk.Frame(nb, bg=BG_PANEL, padx=10, pady=8)
        nb.add(tab_range, text="  對手範圍與決策明細  ")
        self._build_range_tab(tab_range)

    def _build_outs_tab(self, parent: tk.Frame) -> None:
        self._outs_header_var = tk.StringVar(value="翻牌/轉牌階段將顯示精確 Outs 補牌分析")
        tk.Label(
            parent, textvariable=self._outs_header_var,
            bg=BG_PANEL, fg=ACCENT_GOLD, font=(FONT_FAMILY, 10, "bold")
        ).pack(anchor="w", pady=(0, 6))

        self._outs_cards_frame = tk.Frame(parent, bg=BG_CARD, padx=10, pady=8)
        self._outs_cards_frame.pack(fill="x", pady=(0, 8))

        tk.Label(
            parent, text="到河牌 (Showdown) 各最終牌型成型機率：",
            bg=BG_PANEL, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9, "bold")
        ).pack(anchor="w", pady=(2, 4))

        self._dist_canvas = tk.Canvas(parent, bg=BG_CARD, highlightthickness=0, height=200)
        self._dist_canvas.pack(fill="both", expand=True)
        self._dist_canvas.bind("<Configure>", lambda _e: self._draw_hand_dist())

    def _build_range_tab(self, parent: tk.Frame) -> None:
        self._detail_text = tk.Text(
            parent, bg=BG_CARD, fg=TEXT_PRIMARY, relief="flat",
            font=(FONT_FAMILY, 9), wrap="word", padx=10, pady=8
        )
        self._detail_text.pack(fill="both", expand=True)
        self._detail_text.configure(state="disabled")

    # ------------------------------------------------------------------
    # State Sync & User Interactions
    # ------------------------------------------------------------------
    def _load_scenario(self, name: str) -> None:
        cfg = SCENARIOS[name]
        n = cfg["num_players"]
        self._num_players_var.set(n)
        positions = POSITIONS_BY_COUNT[n]
        self._pos_cb.configure(values=list(positions))
        self._hero_pos_var.set(cfg["hero_pos"])

        hero_cards = parse_cards(cfg["hero"])
        board_cards = parse_cards(cfg["board"])
        self._hero_slots = [hero_cards[0], hero_cards[1]]
        self._board_slots = [board_cards[i] if i < len(board_cards) else None for i in range(5)]

        self._pot_var.set(f"{cfg['pot_bb']:.1f}")
        self._to_call_var.set(f"{cfg['to_call_bb']:.1f}")
        self._stack_var.set(f"{cfg['hero_stack_bb']:.1f}")
        self._primary_arch_var.set(cfg["villain_arch"])
        self._sync_arch_combobox()
        self._auto_fold_var.set(True)

        hero_idx = positions.index(cfg["hero_pos"])
        villain_idx = positions.index(cfg["villain_pos"])
        seats: List[PlayerSeat] = []
        for idx, pos in enumerate(positions):
            is_hero = idx == hero_idx
            is_active = is_hero or (idx == villain_idx)
            seats.append(
                PlayerSeat(
                    seat_index=idx,
                    position=pos,
                    is_hero=is_hero,
                    is_active=is_active,
                    stack_bb=cfg["hero_stack_bb"],
                    archetype=cfg["villain_arch"] if idx == villain_idx else "TAG",
                )
            )
        self.state = TableState(
            num_players=n,
            hero_seat_index=hero_idx,
            street=cfg["street"],
            seats=seats,
        )
        self._sync_state_from_inputs()
        self._update_street_buttons()
        self._refresh_table_canvas()
        self._trigger_analysis()

    def _sync_arch_combobox(self) -> None:
        key = self._primary_arch_var.get()
        keys = list(RANGE_PRESETS.keys())
        if key in keys:
            self._arch_cb.current(keys.index(key))

    def _rebuild_seats(self, num_players: int, hero_pos: str) -> None:
        positions = POSITIONS_BY_COUNT[num_players]
        if hero_pos not in positions:
            hero_pos = positions[-1]
            self._hero_pos_var.set(hero_pos)
        hero_idx = positions.index(hero_pos)
        stack = self._safe_float(self._stack_var.get(), 100.0)
        arch = self._primary_arch_var.get()
        # Keep at least 1 opponent active (the seat before Hero or BTN/BB)
        default_villain = (hero_idx - 1) % num_players
        self.state.num_players = num_players
        self.state.hero_seat_index = hero_idx
        self.state.seats = [
            PlayerSeat(
                seat_index=i,
                position=pos,
                is_hero=(i == hero_idx),
                is_active=(i == hero_idx or i == default_villain),
                stack_bb=stack,
                archetype=arch,
            )
            for i, pos in enumerate(positions)
        ]

    def _on_table_size_changed(self) -> None:
        n = self._num_players_var.get()
        positions = POSITIONS_BY_COUNT[n]
        self._pos_cb.configure(values=list(positions))
        self._rebuild_seats(n, self._hero_pos_var.get())
        self._refresh_table_canvas()
        self._trigger_analysis()

    def _on_hero_pos_changed(self) -> None:
        n = self._num_players_var.get()
        positions = POSITIONS_BY_COUNT[n]
        new_pos = self._hero_pos_var.get()
        if new_pos not in positions:
            return
        new_hero_idx = positions.index(new_pos)
        for idx, seat in enumerate(self.state.seats):
            seat.is_hero = idx == new_hero_idx
            if seat.is_hero:
                seat.is_active = True
        self.state.hero_seat_index = new_hero_idx
        if not self.state.active_opponents and len(self.state.seats) > 1:
            opp_idx = (new_hero_idx - 1) % len(self.state.seats)
            self.state.seats[opp_idx].is_active = True
        self._refresh_table_canvas()
        self._trigger_analysis()

    def _set_street(self, street: Street) -> None:
        self.state.street = street
        needed = street.board_size
        # Clear slots beyond current street
        for i in range(needed, 5):
            self._board_slots[i] = None
        self._update_street_buttons()
        self._refresh_table_canvas()
        if len([c for c in self._board_slots[:needed] if c is not None]) == needed:
            self._trigger_analysis()

    def _update_street_buttons(self) -> None:
        for st, btn in self._street_btns.items():
            if st == self.state.street:
                btn.configure(bg=ACCENT_GOLD, fg="#0F172A")
            else:
                btn.configure(bg=BG_ELEVATED, fg=TEXT_SECONDARY)

    def _used_cards(self) -> set[int]:
        used = {c for c in self._hero_slots if c is not None}
        for c in self._board_slots[: self.state.street.board_size]:
            if c is not None:
                used.add(c)
        return used

    def _pick_hero_card(self, slot_idx: int) -> None:
        CardPickerDialog(
            self.root,
            title=f"選擇 Hero 手牌 #{slot_idx + 1}",
            used_cards=self._used_cards(),
            current_card=self._hero_slots[slot_idx],
            four_color=self._four_color_var.get(),
            on_select=lambda card: self._apply_hero_card(slot_idx, card),
        )

    def _apply_hero_card(self, slot_idx: int, card: Optional[int]) -> None:
        self._hero_slots[slot_idx] = card
        self._refresh_table_canvas()
        if all(c is not None for c in self._hero_slots) and all(
            c is not None for c in self._board_slots[: self.state.street.board_size]
        ):
            self._trigger_analysis()

    def _pick_board_card(self, slot_idx: int) -> None:
        if slot_idx >= self.state.street.board_size:
            return
        names = ["翻牌 F1", "翻牌 F2", "翻牌 F3", "轉牌 Turn", "河牌 River"]
        CardPickerDialog(
            self.root,
            title=f"選擇公牌：{names[slot_idx]}",
            used_cards=self._used_cards(),
            current_card=self._board_slots[slot_idx],
            four_color=self._four_color_var.get(),
            on_select=lambda card: self._apply_board_card(slot_idx, card),
        )

    def _apply_board_card(self, slot_idx: int, card: Optional[int]) -> None:
        self._board_slots[slot_idx] = card
        self._refresh_table_canvas()
        if all(c is not None for c in self._hero_slots) and all(
            c is not None for c in self._board_slots[: self.state.street.board_size]
        ):
            self._trigger_analysis()

    def _toggle_seat_active(self, seat_idx: int) -> None:
        seat = self.state.seats[seat_idx]
        if seat.is_hero:
            return
        if seat.is_active and len(self.state.active_opponents) <= 1:
            self._status_var.set("至少需保留 1 位參與底池的對手。")
            return
        seat.is_active = not seat.is_active
        self._refresh_table_canvas()
        self._trigger_analysis()

    def _open_seat_menu(self, seat_idx: int) -> None:
        seat = self.state.seats[seat_idx]
        if seat.is_hero:
            return
        menu = tk.Menu(self.root, tearoff=0, bg=BG_ELEVATED, fg=TEXT_PRIMARY, font=(FONT_FAMILY, 9))
        menu.add_command(
            label="設為棄牌 (Fold)" if seat.is_active else "設為參與底池 (Active)",
            command=lambda: self._toggle_seat_active(seat_idx),
        )
        menu.add_separator()
        for k, preset in RANGE_PRESETS.items():
            menu.add_command(
                label=f"風格：{preset.name_zh}",
                command=lambda key=k: self._set_seat_archetype(seat_idx, key),
            )
        menu.add_separator()
        menu.add_command(
            label="編輯 13×13 自訂手牌範圍...",
            command=lambda: self._edit_seat_custom_range(seat_idx),
        )
        menu.add_command(
            label=f"調整籌碼 (目前 {seat.stack_bb:.0f} BB)...",
            command=lambda: self._edit_seat_stack(seat_idx),
        )
        x = self.root.winfo_pointerx()
        y = self.root.winfo_pointery()
        menu.tk_popup(x, y)

    def _set_seat_archetype(self, seat_idx: int, arch_key: str) -> None:
        seat = self.state.seats[seat_idx]
        seat.archetype = arch_key
        seat.custom_range = None
        seat.is_active = True
        if self.state.active_opponents and self.state.active_opponents[0].seat_index == seat_idx:
            self._primary_arch_var.set(arch_key)
            self._sync_arch_combobox()
        self._refresh_table_canvas()
        self._trigger_analysis()

    def _edit_seat_custom_range(self, seat_idx: int) -> None:
        seat = self.state.seats[seat_idx]
        initial = seat.custom_range if seat.custom_range else preset_range_matrix(seat.archetype)
        RangeEditorDialog(
            self.root,
            title=f"設定 {seat.position} 對手手牌範圍 (13×13)",
            initial_hands=initial,
            on_apply=lambda hands: self._apply_seat_custom_range(seat_idx, hands),
        )

    def _apply_seat_custom_range(self, seat_idx: int, hands: Tuple[str, ...]) -> None:
        if not hands:
            return
        seat = self.state.seats[seat_idx]
        seat.custom_range = hands
        seat.is_active = True
        self._refresh_table_canvas()
        self._trigger_analysis()

    def _edit_seat_stack(self, seat_idx: int) -> None:
        seat = self.state.seats[seat_idx]
        val = simpledialog.askfloat(
            "調整對手籌碼",
            f"輸入 {seat.position} 籌碼深度 (BB)：",
            initialvalue=seat.stack_bb,
            minvalue=1.0,
            maxvalue=10000.0,
            parent=self.root,
        )
        if val is not None:
            seat.stack_bb = val
            self._refresh_table_canvas()
            self._trigger_analysis()

    def _on_primary_arch_selected(self, _e=None) -> None:
        idx = self._arch_cb.current()
        keys = list(RANGE_PRESETS.keys())
        if 0 <= idx < len(keys):
            key = keys[idx]
            self._primary_arch_var.set(key)
            for seat in self.state.active_opponents:
                seat.archetype = key
                seat.custom_range = None
            self._refresh_table_canvas()
            self._trigger_analysis()

    def _edit_primary_villain_range(self) -> None:
        opps = self.state.active_opponents
        if not opps:
            return
        self._edit_seat_custom_range(opps[0].seat_index)

    def _quick_fill_to_call(self, frac: float) -> None:
        pot = max(1.0, self._safe_float(self._pot_var.get(), 10.0))
        val = round(pot * frac, 1)
        self._to_call_var.set(f"{val:.1f}")
        self._trigger_analysis()

    def _on_fold_mode_changed(self) -> None:
        self._trigger_analysis()

    def _on_fold_slider_moved(self) -> None:
        if self._auto_fold_var.get():
            self._auto_fold_var.set(False)
        self._trigger_analysis()

    def _deal_random_hand(self) -> None:
        n_board = self.state.street.board_size
        drawn = random.sample(ALL_CARDS, 2 + n_board)
        self._hero_slots = [drawn[0], drawn[1]]
        self._board_slots = [drawn[2 + i] if i < n_board else None for i in range(5)]
        self._refresh_table_canvas()
        self._trigger_analysis()

    def _reset_hand(self) -> None:
        self._hero_slots = [None, None]
        self._board_slots = [None, None, None, None, None]
        self._last_report = None
        self._refresh_table_canvas()
        self._best_action_lbl.configure(text="請點選牌桌上的 Hero 底牌與公牌")
        self._best_ev_lbl.configure(text="")
        self._summary_lbl.configure(text="")
        for v in self._metric_vars.values():
            v.set("--")
        self._ev_canvas.delete("all")
        self._dist_canvas.delete("all")
        self.tree_canvas.set_trees(None, None)

    def _sync_state_from_inputs(self) -> None:
        self.state.hero_cards = tuple(c for c in self._hero_slots if c is not None)
        need_b = self.state.street.board_size
        self.state.board_cards = tuple(c for c in self._board_slots[:need_b] if c is not None)
        self.state.bb_amount = max(0.01, self._safe_float(self._bb_amount_var.get(), 1.0))
        self.state.sb_amount = self.state.bb_amount * 0.5
        self.state.rake_pct = max(0.0, min(20.0, self._safe_float(self._rake_pct_var.get(), 5.0)))
        self.state.pot_bb = max(0.5, self._safe_float(self._pot_var.get(), 10.0))
        self.state.to_call_bb = max(0.0, self._safe_float(self._to_call_var.get(), 0.0))
        hero_stack = max(1.0, self._safe_float(self._stack_var.get(), 100.0))
        self.state.hero_stack_bb = hero_stack
        if self.state.seats:
            self.state.seats[self.state.hero_seat_index].stack_bb = hero_stack
        self.state.include_implied_odds = self._implied_var.get()
        self.state.villain_fold_to_cbet_pct = (
            None if self._auto_fold_var.get() else self._fold_slider_var.get()
        )

    def _refresh_table_canvas(self) -> None:
        self._sync_state_from_inputs()
        self.table_canvas.set_state(self.state, four_color=self._four_color_var.get())

    # ------------------------------------------------------------------
    # Async Calculation Pipeline
    # ------------------------------------------------------------------
    def _trigger_analysis(self) -> None:
        self._sync_state_from_inputs()
        self.table_canvas.set_state(self.state, four_color=self._four_color_var.get())

        if len(self.state.hero_cards) != 2:
            self._status_var.set("請先點選 2 張 Hero 手牌。")
            return
        need_b = self.state.street.board_size
        if len(self.state.board_cards) != need_b:
            self._status_var.set(f"{self.state.street.label_zh} 尚需點選 {need_b - len(self.state.board_cards)} 張公牌。")
            return

        if self._cancel_event is not None:
            self._cancel_event.set()
        self._cancel_event = threading.Event()
        cancel_ev = self._cancel_event

        self._calc_seq += 1
        seq = self._calc_seq
        self._status_var.set("正在計算真實勝率、EV 與後續勝率樹...")

        # Snapshot TableState copy for thread safety
        snapshot = TableState(
            num_players=self.state.num_players,
            sb_amount=self.state.sb_amount,
            bb_amount=self.state.bb_amount,
            hero_seat_index=self.state.hero_seat_index,
            hero_cards=self.state.hero_cards,
            board_cards=self.state.board_cards,
            street=self.state.street,
            pot_bb=self.state.pot_bb,
            to_call_bb=self.state.to_call_bb,
            hero_stack_bb=self.state.hero_stack_bb,
            villain_stack_bb=self.state.villain_stack_bb,
            rake_pct=self.state.rake_pct,
            rake_cap_bb=self.state.rake_cap_bb,
            villain_fold_to_cbet_pct=self.state.villain_fold_to_cbet_pct,
            include_implied_odds=self.state.include_implied_odds,
            seats=[
                PlayerSeat(
                    seat_index=s.seat_index,
                    position=s.position,
                    is_hero=s.is_hero,
                    is_active=s.is_active,
                    stack_bb=s.stack_bb,
                    archetype=s.archetype,
                    custom_range=s.custom_range,
                )
                for s in self.state.seats
            ],
        )

        def worker():
            try:
                report = analyze_table(snapshot, samples=9000, seed=None, cancel_event=cancel_ev)
                if not cancel_ev.is_set():
                    self._result_queue.put((seq, report, None))
            except Exception as exc:
                if not cancel_ev.is_set():
                    self._result_queue.put((seq, None, str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_result_queue(self) -> None:
        try:
            while True:
                seq, report, err = self._result_queue.get_nowait()
                if err is not None:
                    if seq == self._calc_seq:
                        self._status_var.set(f"計算錯誤：{err}")
                elif report is not None:
                    self._apply_report(seq, report)
        except queue.Empty:
            pass
        if self.root.winfo_exists():
            self.root.after(40, self._poll_result_queue)

    # ------------------------------------------------------------------
    # Screen Card Reader & Calibration Integration
    # ------------------------------------------------------------------
    def _format_reader_status(self) -> str:
        n_reg = len(self._reader_profile.regions)
        nc, nr, ns = self._reader_profile.template_stats()
        if n_reg == 0:
            return "尚未校準牌桌區域"
        return f"[{self._reader_profile.name}] {n_reg}/7 區｜{nc}牌 {nr}點 {ns}花"

    def _open_calibration_dialog(self) -> None:
        CalibrationDialog(
            self.root,
            profiles_dir=self._profiles_dir,
            current_profile=self._reader_profile,
            four_color=self._four_color_var.get(),
            on_profile_saved=self._on_calibration_saved,
        )

    def _on_calibration_saved(self, profile: ReaderProfile) -> None:
        self._reader_profile = profile
        self._hotkey_watcher.set_key(profile.hotkey)
        self._read_now_btn.configure(text=f"⚡ 立即讀牌 ({profile.hotkey})")
        if profile.regions:
            self._hotkey_enabled_var.set(True)
        self._last_scan_signature = None
        self._reader_status_var.set(self._format_reader_status())

    def _poll_screen_reader(self) -> None:
        try:
            if self._hotkey_enabled_var.get() and self._reader_profile.regions:
                if self._hotkey_watcher.poll_pressed():
                    self._read_screen_cards(manual=True)
            if self._auto_scan_var.get() and self._reader_profile.regions:
                self._scan_tick_counter += 1
                if self._scan_tick_counter >= 16:  # ~1.5s interval
                    self._scan_tick_counter = 0
                    self._read_screen_cards(manual=False)
        except Exception:
            pass
        if self.root.winfo_exists():
            self.root.after(90, self._poll_screen_reader)

    def _read_screen_cards(self, manual: bool = True) -> None:
        if not self._reader_profile.regions:
            if manual:
                self._reader_status_var.set("請先點「螢幕讀牌校準」框選牌位")
                self._open_calibration_dialog()
            return

        captured: Dict[str, np.ndarray] = {}
        for sk in SLOT_KEYS:
            reg = self._reader_profile.regions.get(sk)
            if reg is None:
                continue
            try:
                captured[sk] = capture_region(reg.x, reg.y, reg.w, reg.h)
            except Exception as exc:
                if manual:
                    self._reader_status_var.set(f"截圖失敗：{exc}")
                return

        matcher = TemplateMatcher(self._reader_profile)
        results = matcher.match_all(captured)

        h0 = results.get("hero_0").card if "hero_0" in results else None
        h1 = results.get("hero_1").card if "hero_1" in results else None
        board_cards = [
            results[f"board_{i}"].card if f"board_{i}" in results else None
            for i in range(5)
        ]

        sig = (h0, h1, *board_cards)
        if not manual and sig == self._last_scan_signature:
            return
        self._last_scan_signature = sig

        # Determine sequential board count (0=Preflop, 3=Flop, 4=Turn, 5=River)
        valid_board: List[int] = []
        for c in board_cards:
            if c is None:
                break
            valid_board.append(c)

        if h0 is None or h1 is None:
            if manual:
                self._reader_status_var.set("未辨識到完整 Hero 手牌（請檢查校準樣板）")
            return

        if len(valid_board) >= 5:
            new_street = Street.RIVER
            new_board = valid_board[:5]
        elif len(valid_board) == 4:
            new_street = Street.TURN
            new_board = valid_board[:4]
        elif len(valid_board) >= 3:
            new_street = Street.FLOP
            new_board = valid_board[:3]
        else:
            new_street = Street.PREFLOP
            new_board = []

        self._hero_slots = [h0, h1]
        self._board_slots = [new_board[i] if i < len(new_board) else None for i in range(5)]
        self.state.street = new_street
        self._update_street_buttons()

        hero_txt = f"{card_to_pretty(h0)} {card_to_pretty(h1)}"
        board_txt = " ".join(card_to_pretty(c) for c in new_board) if new_board else "無公牌"
        self._reader_status_var.set(f"已讀取：{hero_txt} | {board_txt}")
        self._trigger_analysis()

    def _apply_report(self, seq: int, report: AnalysisReport) -> None:
        if seq != self._calc_seq:
            return
        self._last_report = report

        best = report.best_action
        bb_val = self.state.bb_amount
        ev_cash = best.ev_bb * bb_val
        ev_col = GREEN_EV if best.ev_bb >= 0 else RED_EV
        ev_bg = GREEN_SOFT if best.ev_bb >= 0 else RED_SOFT

        self._best_action_lbl.configure(text=best.label, fg=ev_col)
        self._best_ev_lbl.configure(
            text=f"EV: {best.ev_bb:+.2f} BB (${ev_cash:+.2f})",
            fg=ev_col, bg=ev_bg,
        )
        self._method_lbl.configure(
            text=f"{report.equity.method} ({report.equity.samples:,} 次)｜對手 {report.equity.active_opp_combos} 組牌"
        )

        self._metric_vars["eq"].set(f"{report.equity.equity_pct:.1f}%")
        self._metric_vars["odds"].set(f"{report.pot_odds_pct:.1f}%" if self.state.to_call_bb > 0 else "0.0% (免費)")
        outs_n = report.equity.outs.total_outs if report.equity.outs else 0
        self._metric_vars["outs"].set(f"{outs_n} 張" if report.equity.outs else "--")
        self._metric_vars["spr"].set(f"{report.spr:.2f}")
        self._metric_vars["mdf"].set(f"{report.mdf_pct:.1f}%")
        self._summary_lbl.configure(text=report.summary_zh)

        self._draw_ev_bars()
        self.tree_canvas.set_trees(report.decision_tree, report.outcome_tree)
        self._update_outs_tab()
        self._draw_hand_dist()
        self._update_range_tab()

        self._status_var.set(
            f"計算完成｜勝 {report.equity.win_pct:.1f}% / 平 {report.equity.tie_pct:.1f}% / 負 {report.equity.lose_pct:.1f}%"
        )

    # ------------------------------------------------------------------
    # Charts & Detail Tabs
    # ------------------------------------------------------------------
    def _draw_ev_bars(self) -> None:
        c = self._ev_canvas
        c.delete("all")
        if self._last_report is None:
            return
        actions = self._last_report.actions[:5]
        if not actions:
            return

        w = max(400, c.winfo_width())
        row_h = 26
        c.configure(height=max(90, len(actions) * row_h + 6))

        max_abs = max(max(abs(a.ev_bb) for a in actions), 1.0)
        label_w = 195
        val_w = 115
        bar_area = max(80, w - label_w - val_w - 20)
        zero_x = label_w + bar_area * 0.32  # Allow negative bars on left, positive on right

        for idx, act in enumerate(actions):
            y = idx * row_h + 14
            name_col = ACCENT_GOLD if act.is_best else TEXT_PRIMARY
            prefix = "★ " if act.is_best else "   "
            c.create_text(
                6, y, anchor="w",
                text=prefix + act.label,
                fill=name_col, font=(FONT_FAMILY, 9, "bold" if act.is_best else "normal"),
            )

            # Baseline
            c.create_line(zero_x, y - 9, zero_x, y + 9, fill=BORDER_SUBTLE, width=1)

            if act.ev_bb >= 0:
                bw = (act.ev_bb / max_abs) * (bar_area * 0.65)
                x1, x2 = zero_x, zero_x + max(2.0, bw)
                col = GREEN_EV if act.is_best else "#16A34A"
            else:
                bw = (abs(act.ev_bb) / max_abs) * (bar_area * 0.30)
                x1, x2 = zero_x - max(2.0, bw), zero_x
                col = RED_EV

            c.create_rectangle(x1, y - 7, x2, y + 7, fill=col, outline="")
            c.create_text(
                w - 8, y, anchor="e",
                text=f"{act.ev_bb:+.2f} BB  (棄牌{act.fold_equity_pct:.0f}%)",
                fill=col if act.ev_bb != 0 else TEXT_SECONDARY,
                font=(FONT_FAMILY, 8, "bold"),
            )

    def _update_outs_tab(self) -> None:
        for child in self._outs_cards_frame.winfo_children():
            child.destroy()

        if self._last_report is None or self._last_report.equity.outs is None:
            self._outs_header_var.set("僅翻牌 (Flop) 與轉牌 (Turn) 階段有後續補牌 (Outs)。")
            tk.Label(
                self._outs_cards_frame, text="目前無需計算補牌。",
                bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_FAMILY, 9)
            ).pack(anchor="w")
            return

        outs = self._last_report.equity.outs
        self._outs_header_var.set(
            f"共 {outs.total_outs} 張補牌 (Outs)｜下一張命中率 {outs.turn_hit_pct:.1f}%｜"
            f"到河牌命中率 {outs.river_hit_pct:.1f}%"
        )
        if outs.total_outs == 0:
            tk.Label(
                self._outs_cards_frame, text="目前沒有可直接升級為高牌型的乾淨補牌。",
                bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9)
            ).pack(anchor="w")
            return

        four_c = self._four_color_var.get()
        for label, cards in outs.by_label.items():
            row = tk.Frame(self._outs_cards_frame, bg=BG_CARD)
            row.pack(fill="x", pady=2)
            tk.Label(
                row, text=f"{label} ({len(cards)}張)：",
                bg=BG_CARD, fg=ACCENT_BLUE, font=(FONT_FAMILY, 9, "bold"), width=18, anchor="w"
            ).pack(side="left")
            chips = tk.Frame(row, bg=BG_CARD)
            chips.pack(side="left", fill="x", expand=True)
            for card in cards[:15]:
                fg = suit_color(card & 3, four_color=four_c)
                tk.Label(
                    chips, text=card_to_pretty(card),
                    bg="#F1F5F9", fg=fg, padx=5, pady=1,
                    font=(FONT_FAMILY, 8, "bold")
                ).pack(side="left", padx=2, pady=1)

    def _draw_hand_dist(self) -> None:
        c = self._dist_canvas
        c.delete("all")
        if self._last_report is None:
            return
        dist = self._last_report.equity.hand_distribution
        w = max(380, c.winfo_width())
        items = list(reversed(list(HandCategory)))
        row_h = 21
        c.configure(height=len(items) * row_h + 12)

        bar_x = 135
        bar_max = max(100, w - bar_x - 70)
        for idx, cat in enumerate(items):
            pct = dist.get(cat, 0.0)
            y = idx * row_h + 14
            c.create_text(
                10, y, anchor="w",
                text=HAND_CATEGORY_NAMES_ZH[cat],
                fill=TEXT_PRIMARY if pct >= 1.0 else TEXT_MUTED,
                font=(FONT_FAMILY, 8, "bold" if pct >= 5.0 else "normal"),
            )
            c.create_rectangle(bar_x, y - 6, bar_x + bar_max, y + 6, fill=BG_ELEVATED, outline="")
            if pct > 0.05:
                fill_w = max(2.0, bar_max * min(1.0, pct / 100.0))
                col = ACCENT_GOLD if cat >= HandCategory.STRAIGHT else ACCENT_BLUE
                c.create_rectangle(bar_x, y - 6, bar_x + fill_w, y + 6, fill=col, outline="")
            c.create_text(
                w - 10, y, anchor="e",
                text=f"{pct:.1f}%",
                fill=TEXT_PRIMARY if pct >= 1.0 else TEXT_MUTED,
                font=(FONT_FAMILY, 8),
            )

    def _update_range_tab(self) -> None:
        t = self._detail_text
        t.configure(state="normal")
        t.delete("1.0", "end")
        if self._last_report is None:
            t.configure(state="disabled")
            return

        r = self._last_report
        lines = [
            f"【牌桌狀態】{self.state.street.label_zh}｜人數 {self.state.num_players} 人｜"
            f"Hero: {self.state.seats[self.state.hero_seat_index].position} ({'有利位置 IP' if self.state.is_hero_ip else '不利位置 OOP'})",
            f"【籌碼與底池】底池 {self.state.pot_bb:.1f} BB｜需跟注 {self.state.to_call_bb:.1f} BB｜"
            f"有效籌碼 {self.state.effective_stack_bb:.1f} BB｜SPR = {r.spr:.2f}",
            f"【勝率統計】總 Equity {r.equity.equity_pct:.2f}% (勝 {r.equity.win_pct:.2f}% / 平 {r.equity.tie_pct:.2f}% / 敗 {r.equity.lose_pct:.2f}%)",
            "",
            "【活躍對手範圍設定】",
        ]
        for opp in self.state.active_opponents:
            if opp.custom_range:
                combos = sum(combo_count_for_hand(h) for h in opp.custom_range)
                desc = f"自訂範圍 ({combos}/1326 組合, {combos/1326*100:.1f}%)"
            else:
                preset = RANGE_PRESETS.get(opp.archetype, RANGE_PRESETS["TAG"])
                desc = f"{preset.name_zh} — {preset.description}"
            lines.append(f"  • {opp.position} (籌碼 {opp.stack_bb:.0f} BB)：{desc}")

        lines.append("")
        lines.append("【各動作 EV 詳細分析】")
        for act in r.actions:
            star = "★ " if act.is_best else "  "
            lines.append(
                f"{star}{act.label} → 調整後 EV: {act.ev_bb:+.2f} BB (原始 EV: {act.ev_raw_bb:+.2f} BB)\n"
                f"      {act.note}"
            )

        t.insert("1.0", "\n".join(lines))
        t.configure(state="disabled")

    @staticmethod
    def _safe_float(text: str, default: float) -> float:
        try:
            return float(text.strip())
        except Exception:
            return default


def run_app() -> None:
    """Entry point to launch the Tkinter desktop window."""
    enable_windows_dpi_awareness()
    root = tk.Tk()
    PokerAssistantApp(root)
    root.mainloop()
