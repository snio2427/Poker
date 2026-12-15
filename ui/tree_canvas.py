"""Interactive collapsible Win % Probability & Decision Tree canvas."""

import tkinter as tk
from typing import Dict, List, Optional, Set, Tuple

from poker_engine.models import TreeNode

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
    RED_EV,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    draw_rounded_rect,
)


class TreeCanvas(tk.Frame):
    """Scrollable, collapsible visual tree for subsequent Win % and EV branches."""

    NODE_W = 244
    NODE_H = 74
    X_GAP = 64
    Y_GAP = 16

    def __init__(self, parent: tk.Widget):
        super().__init__(parent, bg=BG_PANEL)
        self._decision_tree: Optional[TreeNode] = None
        self._outcome_tree: Optional[TreeNode] = None
        self._mode: str = "outcome"  # "outcome" or "decision"
        self._collapsed: Set[str] = set()

        # Mode switch toolbar
        bar = tk.Frame(self, bg=BG_PANEL, pady=4)
        bar.pack(fill="x", padx=4)

        self._btn_outcome = tk.Button(
            bar,
            text="後續牌面勝率分支樹 (Street Win % Tree)",
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
            command=lambda: self.set_mode("outcome"),
        )
        self._btn_outcome.pack(side="left")

        self._btn_decision = tk.Button(
            bar,
            text="行動決策 EV 樹 (Action → Villain → Runout)",
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
            command=lambda: self.set_mode("decision"),
        )
        self._btn_decision.pack(side="left", padx=6)

        tk.Button(
            bar,
            text="全部展開",
            bg=BG_ELEVATED,
            fg=TEXT_SECONDARY,
            relief="flat",
            padx=8,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 8),
            command=self._expand_all,
        ).pack(side="right")

        # Scrollable canvas area
        wrap = tk.Frame(self, bg=BG_MAIN)
        wrap.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(
            wrap,
            bg=BG_MAIN,
            highlightthickness=0,
        )
        self.vbar = tk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.hbar = tk.Scrollbar(wrap, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self.vbar.set, xscrollcommand=self.hbar.set)

        self.vbar.pack(side="right", fill="y")
        self.hbar.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)

        # Panning & mouse-wheel scrolling
        self.canvas.bind("<ButtonPress-1>", self._on_pan_start)
        self.canvas.bind("<B1-Motion>", self._on_pan_move)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)

        self._update_mode_buttons()

    def set_trees(self, decision_tree: Optional[TreeNode], outcome_tree: Optional[TreeNode]) -> None:
        self._decision_tree = decision_tree
        self._outcome_tree = outcome_tree
        self._collapsed.clear()
        # In decision mode, collapse deep grandchildren by default so overview is clean
        if decision_tree:
            for act_node in decision_tree.children:
                for resp in act_node.children:
                    if resp.children:
                        self._collapsed.add(resp.node_id)
        self.redraw()

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        self._update_mode_buttons()
        self.redraw()

    def _expand_all(self) -> None:
        self._collapsed.clear()
        self.redraw()

    def _update_mode_buttons(self) -> None:
        if self._mode == "outcome":
            self._btn_outcome.configure(bg=ACCENT_GOLD, fg="#0F172A")
            self._btn_decision.configure(bg=BG_ELEVATED, fg=TEXT_SECONDARY)
        else:
            self._btn_outcome.configure(bg=BG_ELEVATED, fg=TEXT_SECONDARY)
            self._btn_decision.configure(bg=ACCENT_GOLD, fg="#0F172A")

    def _on_pan_start(self, event: tk.Event) -> None:
        self.canvas.scan_mark(event.x, event.y)

    def _on_pan_move(self, event: tk.Event) -> None:
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _on_mousewheel(self, event: tk.Event) -> None:
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _toggle_node(self, node_id: str) -> None:
        if node_id in self._collapsed:
            self._collapsed.discard(node_id)
        else:
            self._collapsed.add(node_id)
        self.redraw()

    def redraw(self) -> None:
        c = self.canvas
        c.delete("all")
        root = self._outcome_tree if self._mode == "outcome" else self._decision_tree
        if root is None:
            c.create_text(
                240, 120,
                text="請選擇 2 張底牌並點擊「立即分析」，即可生成後續勝利 % 樹狀圖。",
                fill=TEXT_MUTED,
                font=(FONT_FAMILY, 10),
            )
            c.configure(scrollregion=(0, 0, 500, 240))
            return

        positions: Dict[str, Tuple[float, float]] = {}
        self._layout_subtree(root, depth=0, y_start=24.0, positions=positions)

        max_x = max((x for x, _ in positions.values()), default=0) + self.NODE_W + 40
        max_y = max((y for _, y in positions.values()), default=0) + self.NODE_H + 40

        self._draw_edges(root, positions)
        self._draw_nodes(root, positions)
        c.configure(scrollregion=(0, 0, max_x, max_y))

    def _subtree_height(self, node: TreeNode) -> float:
        visible_children = [] if node.node_id in self._collapsed else node.children
        if not visible_children:
            return self.NODE_H + self.Y_GAP
        return sum(self._subtree_height(ch) for ch in visible_children)

    def _layout_subtree(
        self,
        node: TreeNode,
        depth: int,
        y_start: float,
        positions: Dict[str, Tuple[float, float]],
    ) -> float:
        x = 24.0 + depth * (self.NODE_W + self.X_GAP)
        visible_children = [] if node.node_id in self._collapsed else node.children
        if not visible_children:
            positions[node.node_id] = (x, y_start)
            return self.NODE_H + self.Y_GAP

        cur_y = y_start
        child_centers: List[float] = []
        for ch in visible_children:
            h_ch = self._layout_subtree(ch, depth + 1, cur_y, positions)
            _, cy = positions[ch.node_id]
            child_centers.append(cy)
            cur_y += h_ch

        mid_y = (child_centers[0] + child_centers[-1]) / 2.0
        positions[node.node_id] = (x, mid_y)
        return cur_y - y_start

    def _draw_edges(
        self, node: TreeNode, positions: Dict[str, Tuple[float, float]]
    ) -> None:
        if node.node_id in self._collapsed:
            return
        px, py = positions[node.node_id]
        x1 = px + self.NODE_W
        y1 = py + self.NODE_H / 2.0

        for ch in node.children:
            cx, cy = positions[ch.node_id]
            x2 = cx
            y2 = cy + self.NODE_H / 2.0
            mid_x = (x1 + x2) / 2.0

            line_col = GREEN_EV if ch.win_pct >= 55 else (AMBER_WARN if ch.win_pct >= 35 else BORDER_SUBTLE)
            self.canvas.create_line(
                x1, y1, mid_x, y1, mid_x, y2, x2, y2,
                smooth=True, width=2, fill=line_col,
            )

            # Probability badge on edge
            lx = mid_x
            ly = (y1 + y2) / 2.0
            if node.node_type == "action" and ch.node_type in ("card_bucket", "showdown"):
                prob_txt = f"{ch.branch_prob_pct:.1f}%"
            elif node.node_type == "root" and ch.node_type == "action":
                prob_txt = "選項"
            else:
                prob_txt = f"{ch.branch_prob_pct:.1f}%"

            draw_rounded_rect(
                self.canvas, lx - 22, ly - 10, lx + 22, ly + 10,
                radius=6, fill="#0B131C", outline=line_col, width=1,
            )
            self.canvas.create_text(
                lx, ly, text=prob_txt,
                fill=TEXT_PRIMARY, font=(FONT_FAMILY, 7, "bold"),
            )
            self._draw_edges(ch, positions)

    def _draw_nodes(
        self, node: TreeNode, positions: Dict[str, Tuple[float, float]]
    ) -> None:
        x, y = positions[node.node_id]
        w, h = self.NODE_W, self.NODE_H

        if node.node_type == "root":
            border = ACCENT_GOLD
            bg = "#1E293B"
        elif "★最佳" in node.title:
            border = GREEN_EV
            bg = "#132A1E"
        elif node.win_pct >= 55:
            border = GREEN_EV
            bg = BG_CARD
        elif node.win_pct >= 35:
            border = ACCENT_BLUE
            bg = BG_CARD
        else:
            border = BORDER_SUBTLE
            bg = BG_CARD

        draw_rounded_rect(
            self.canvas, x, y, x + w, y + h, radius=8,
            fill=bg, outline=border, width=1.8,
        )

        # Title (truncated cleanly if long)
        title_txt = node.title if len(node.title) <= 24 else node.title[:23] + "…"
        self.canvas.create_text(
            x + 10, y + 14, anchor="w", text=title_txt,
            fill=ACCENT_GOLD if node.node_type == "root" else TEXT_PRIMARY,
            font=(FONT_FAMILY, 9, "bold"),
        )

        # Subtitle
        sub_txt = node.subtitle if len(node.subtitle) <= 30 else node.subtitle[:29] + "…"
        self.canvas.create_text(
            x + 10, y + 32, anchor="w", text=sub_txt,
            fill=TEXT_SECONDARY, font=(FONT_FAMILY, 8),
        )

        # Win % progress bar at bottom of node
        bar_x1, bar_y1 = x + 10, y + 48
        bar_w = w - 82
        bar_h = 12
        self.canvas.create_rectangle(
            bar_x1, bar_y1, bar_x1 + bar_w, bar_y1 + bar_h,
            fill=BG_ELEVATED, outline="",
        )
        fill_w = max(2.0, bar_w * min(1.0, max(0.0, node.win_pct / 100.0)))
        bar_col = GREEN_EV if node.win_pct >= 55 else (AMBER_WARN if node.win_pct >= 35 else RED_EV)
        self.canvas.create_rectangle(
            bar_x1, bar_y1, bar_x1 + fill_w, bar_y1 + bar_h,
            fill=bar_col, outline="",
        )
        self.canvas.create_text(
            bar_x1 + bar_w + 6, bar_y1 + bar_h / 2, anchor="w",
            text=f"勝率 {node.win_pct:.1f}%",
            fill=bar_col, font=(FONT_FAMILY, 8, "bold"),
        )

        # Expand / Collapse button if node has children
        if node.children:
            t_tag = f"toggle_{node.node_id}"
            is_col = node.node_id in self._collapsed
            bx, by = x + w - 12, y + 14
            self.canvas.create_oval(
                bx - 9, by - 9, bx + 9, by + 9,
                fill=BG_ELEVATED, outline=ACCENT_BLUE, width=1, tags=t_tag,
            )
            self.canvas.create_text(
                bx, by, text="+" if is_col else "−",
                fill=TEXT_PRIMARY, font=(FONT_FAMILY, 9, "bold"), tags=t_tag,
            )
            self.canvas.tag_bind(t_tag, "<Button-1>", lambda _e, nid=node.node_id: self._toggle_node(nid))

        if node.node_id not in self._collapsed:
            for ch in node.children:
                self._draw_nodes(ch, positions)
