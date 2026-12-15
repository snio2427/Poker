"""Screen region snipping overlay and card template calibration dialog."""

import os
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

from poker_engine.cards import card_to_pretty, card_to_str
from screen_reader import (
    SLOT_KEYS,
    SLOT_LABELS_ZH,
    CardRegion,
    ReaderProfile,
    TemplateMatcher,
    capture_full_virtual_screen,
    capture_region,
)
from screen_reader.capture import VK_CODES

from .card_picker import CardPickerDialog
from .theme import (
    ACCENT_BLUE,
    ACCENT_GOLD,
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
)


def numpy_rgb_to_photoimage(rgb: np.ndarray, scale: int = 1) -> tk.PhotoImage:
    """Convert an RGB uint8 numpy array to a Tk PhotoImage via PPM P6 bytes."""
    arr = np.clip(rgb, 0, 255).astype(np.uint8)
    if scale > 1:
        arr = np.repeat(np.repeat(arr, scale, axis=0), scale, axis=1)
    h, w = arr.shape[:2]
    header = f"P6 {w} {h} 255\n".encode("ascii")
    return tk.PhotoImage(data=header + arr.tobytes(), format="PPM")


def _fit_preview(rgb: np.ndarray, max_w: int = 68, max_h: int = 54) -> np.ndarray:
    """Scale captured RGB patch cleanly to fit preview box without Pillow."""
    sh, sw = rgb.shape[:2]
    if sh <= 0 or sw <= 0:
        return np.zeros((max_h, max_w, 3), dtype=np.uint8)
    scale = min(max_w / sw, max_h / sh)
    tw = max(12, int(round(sw * scale)))
    th = max(12, int(round(sh * scale)))
    y_idx = np.clip((np.arange(th) * (sh / th)).astype(np.int32), 0, sh - 1)
    x_idx = np.clip((np.arange(tw) * (sw / tw)).astype(np.int32), 0, sw - 1)
    return rgb[np.ix_(y_idx, x_idx)]


class ScreenSnipOverlay(tk.Toplevel):
    """Fullscreen frozen-screenshot overlay for dragging card region boxes."""

    def __init__(
        self,
        parent: tk.Widget,
        screenshot: np.ndarray,
        bounds: Tuple[int, int, int, int],
        slots_to_capture: List[str],
        existing_regions: Dict[str, CardRegion],
        on_done: Callable[[Dict[str, CardRegion]], None],
    ):
        super().__init__(parent)
        self._vx, self._vy, self._vw, self._vh = bounds
        self._slots = slots_to_capture
        self._idx = 0
        self._captured: Dict[str, CardRegion] = dict(existing_regions)
        self._on_done = on_done

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.geometry(f"{self._vw}x{self._vh}+{self._vx}+{self._vy}")
        self.configure(cursor="crosshair")

        self._photo = numpy_rgb_to_photoimage(screenshot)
        self.canvas = tk.Canvas(self, width=self._vw, height=self._vh, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)

        self._start_x = 0
        self._start_y = 0
        self._rect_id: Optional[int] = None
        self._banner_id: Optional[int] = None
        self._banner_txt_id: Optional[int] = None

        self._draw_existing_boxes()
        self._update_banner()

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Button-3>", lambda _e: self._skip_or_finish())
        self.bind("<Escape>", lambda _e: self._cancel())
        self.focus_force()

    def _draw_existing_boxes(self) -> None:
        self.canvas.delete("existing_box")
        for key, reg in self._captured.items():
            lx = reg.x - self._vx
            ly = reg.y - self._vy
            self.canvas.create_rectangle(
                lx, ly, lx + reg.w, ly + reg.h,
                outline=ACCENT_BLUE, width=2, tags="existing_box"
            )
            self.canvas.create_text(
                lx + 2, max(12, ly - 10), anchor="w",
                text=SLOT_LABELS_ZH.get(key, key),
                fill=ACCENT_BLUE, font=(FONT_FAMILY, 9, "bold"),
                tags="existing_box",
            )

    def _update_banner(self) -> None:
        if self._banner_id:
            self.canvas.delete(self._banner_id)
        if self._banner_txt_id:
            self.canvas.delete(self._banner_txt_id)
        slot_key = self._slots[self._idx]
        slot_name = SLOT_LABELS_ZH.get(slot_key, slot_key)
        msg = (
            f"請拖曳框選【{slot_name}】的左上角點數+花色區域 ({self._idx + 1}/{len(self._slots)})"
            "  ｜  右鍵：跳過此格  ｜  ESC：結束/取消"
        )
        cx = self._vw // 2
        self._banner_id = self.canvas.create_rectangle(
            cx - 380, 12, cx + 380, 48, fill="#0B1117", outline=ACCENT_GOLD, width=2
        )
        self._banner_txt_id = self.canvas.create_text(
            cx, 30, text=msg, fill=ACCENT_GOLD, font=(FONT_FAMILY, 11, "bold")
        )

    def _on_press(self, event: tk.Event) -> None:
        self._start_x = event.x
        self._start_y = event.y
        if self._rect_id:
            self.canvas.delete(self._rect_id)
        self._rect_id = self.canvas.create_rectangle(
            event.x, event.y, event.x, event.y,
            outline=GREEN_EV, width=2.5
        )

    def _on_drag(self, event: tk.Event) -> None:
        if self._rect_id:
            self.canvas.coords(self._rect_id, self._start_x, self._start_y, event.x, event.y)

    def _on_release(self, event: tk.Event) -> None:
        x1 = min(self._start_x, event.x)
        y1 = min(self._start_y, event.y)
        x2 = max(self._start_x, event.x)
        y2 = max(self._start_y, event.y)
        w = x2 - x1
        h = y2 - y1
        if w < 10 or h < 10:
            if self._rect_id:
                self.canvas.delete(self._rect_id)
                self._rect_id = None
            return

        slot_key = self._slots[self._idx]
        self._captured[slot_key] = CardRegion(
            x=self._vx + x1, y=self._vy + y1, w=w, h=h
        )
        self._draw_existing_boxes()
        self._idx += 1
        if self._idx >= len(self._slots):
            self._finish()
        else:
            self._update_banner()

    def _skip_or_finish(self) -> None:
        self._idx += 1
        if self._idx >= len(self._slots):
            self._finish()
        else:
            self._update_banner()

    def _finish(self) -> None:
        self.destroy()
        self._on_done(self._captured)

    def _cancel(self) -> None:
        self.destroy()
        self._on_done(self._captured)


class CalibrationDialog(tk.Toplevel):
    """Calibration & Template Recording window for screen card reading."""

    def __init__(
        self,
        parent: tk.Widget,
        profiles_dir: str,
        current_profile: ReaderProfile,
        four_color: bool,
        on_profile_saved: Callable[[ReaderProfile], None],
    ):
        super().__init__(parent)
        self.title("螢幕截圖讀牌校準與樣板錄製")
        self.geometry("860x660")
        self.configure(bg=BG_PANEL)
        self.transient(parent.winfo_toplevel())
        self.grab_set()

        self._profiles_dir = profiles_dir
        self._profile = current_profile
        self._four_color = four_color
        self._on_saved = on_profile_saved
        self._matcher = TemplateMatcher(self._profile)

        self._live_patches: Dict[str, np.ndarray] = {}
        self._preview_photos: Dict[str, tk.PhotoImage] = {}
        self._row_widgets: Dict[str, dict] = {}

        self._profile_var = tk.StringVar(value=self._profile.name)
        self._hotkey_var = tk.StringVar(value=self._profile.hotkey)
        self._thresh_var = tk.DoubleVar(value=self._profile.confidence_threshold)
        self._stats_var = tk.StringVar()

        self._build_ui()
        self._refresh_rows_from_profile()
        self._center_on_parent(parent)

    def _build_ui(self) -> None:
        # Top profile & actions bar
        top = tk.Frame(self, bg=BG_CARD, padx=12, pady=10, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        top.pack(fill="x", padx=10, pady=(10, 6))

        tk.Label(top, text="設定檔:", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9)).pack(side="left")
        profiles = self._list_profile_names()
        self._prof_cb = ttk.Combobox(top, textvariable=self._profile_var, values=profiles, state="readonly", width=14)
        self._prof_cb.pack(side="left", padx=(4, 4))
        self._prof_cb.bind("<<ComboboxSelected>>", self._on_switch_profile)

        tk.Button(
            top, text="新增設定檔", bg=BG_ELEVATED, fg=TEXT_PRIMARY,
            relief="flat", padx=8, pady=3, cursor="hand2", font=(FONT_FAMILY, 8),
            command=self._create_new_profile,
        ).pack(side="left", padx=(2, 12))

        tk.Label(top, text="讀牌快捷鍵:", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9)).pack(side="left")
        ttk.Combobox(
            top, textvariable=self._hotkey_var, values=list(VK_CODES.keys()),
            state="readonly", width=5
        ).pack(side="left", padx=(4, 12))

        tk.Label(top, text="辨識門檻:", bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9)).pack(side="left")
        tk.Scale(
            top, from_=0.55, to=0.92, resolution=0.02, orient="horizontal",
            variable=self._thresh_var, bg=BG_CARD, fg=TEXT_PRIMARY,
            highlightthickness=0, troughcolor=BG_ELEVATED, length=110,
        ).pack(side="left", padx=4)

        tk.Label(
            top, textvariable=self._stats_var,
            bg=BG_CARD, fg=ACCENT_BLUE, font=(FONT_FAMILY, 8, "bold")
        ).pack(side="right")

        # Instructions + Primary Action Buttons
        guide = tk.Frame(self, bg=BG_PANEL, padx=12, pady=4)
        guide.pack(fill="x")
        tk.Label(
            guide,
            text="使用步驟：① 點擊「連續框選 7 牌位」框選牌桌每張牌的【左上角點數+花色】 → ② 點擊「擷取並測試辨識」 → ③ 標記尚未錄製的牌面或空槽位（錄滿 13 種點數+4 種花色即可辨識整副 52 張牌！）",
            bg=BG_PANEL, fg=TEXT_SECONDARY, wraplength=820, justify="left", font=(FONT_FAMILY, 8),
        ).pack(anchor="w", pady=(0, 6))

        btn_row = tk.Frame(guide, bg=BG_PANEL)
        btn_row.pack(fill="x")
        tk.Button(
            btn_row, text="📐 連續框選 7 個牌位區域",
            bg=ACCENT_GOLD, fg="#0F172A", relief="flat", padx=12, pady=5,
            cursor="hand2", font=(FONT_FAMILY, 9, "bold"),
            command=lambda: self._start_snip(list(SLOT_KEYS)),
        ).pack(side="left")

        tk.Button(
            btn_row, text="📷 立即擷取畫面預覽與辨識",
            bg=ACCENT_BLUE, fg="#0F172A", relief="flat", padx=12, pady=5,
            cursor="hand2", font=(FONT_FAMILY, 9, "bold"),
            command=self._capture_and_preview,
        ).pack(side="left", padx=8)

        tk.Button(
            btn_row, text="清空已錄製樣板",
            bg=BG_ELEVATED, fg=RED_EV, relief="flat", padx=10, pady=5,
            cursor="hand2", font=(FONT_FAMILY, 8),
            command=self._clear_templates,
        ).pack(side="right")

        # 7 Slot Rows
        table = tk.Frame(self, bg=BG_CARD, padx=10, pady=8, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        table.pack(fill="both", expand=True, padx=10, pady=8)

        headers = ("牌位", "螢幕座標 (x, y, w, h)", "即時截圖預覽", "辨識結果", "框選與錄製樣板")
        widths = (13, 20, 12, 22, 34)
        hdr = tk.Frame(table, bg=BG_ELEVATED, pady=4)
        hdr.pack(fill="x", pady=(0, 4))
        for text, w in zip(headers, widths):
            tk.Label(
                hdr, text=text, width=w, anchor="w",
                bg=BG_ELEVATED, fg=ACCENT_GOLD, font=(FONT_FAMILY, 8, "bold"), padx=6
            ).pack(side="left")

        for slot_key in SLOT_KEYS:
            row = tk.Frame(table, bg=BG_CARD, pady=4, highlightbackground="#223042", highlightthickness=1)
            row.pack(fill="x", pady=2)

            tk.Label(
                row, text=SLOT_LABELS_ZH[slot_key], width=13, anchor="w",
                bg=BG_CARD, fg=TEXT_PRIMARY, font=(FONT_FAMILY, 9, "bold"), padx=6
            ).pack(side="left")

            coord_var = tk.StringVar(value="尚未框選")
            tk.Label(
                row, textvariable=coord_var, width=20, anchor="w",
                bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 8), padx=4
            ).pack(side="left")

            preview_lbl = tk.Label(row, bg="#0B1117", width=72, height=48, text="無畫面", fg=TEXT_MUTED, font=(FONT_FAMILY, 7))
            preview_lbl.pack(side="left", padx=8)

            res_var = tk.StringVar(value="--")
            res_lbl = tk.Label(
                row, textvariable=res_var, width=22, anchor="w",
                bg=BG_CARD, fg=TEXT_SECONDARY, font=(FONT_FAMILY, 9, "bold"), padx=4
            )
            res_lbl.pack(side="left")

            ops = tk.Frame(row, bg=BG_CARD)
            ops.pack(side="left", fill="x", expand=True, padx=4)
            tk.Button(
                ops, text="框選", bg=BG_ELEVATED, fg=TEXT_PRIMARY,
                relief="flat", padx=7, pady=3, cursor="hand2", font=(FONT_FAMILY, 8),
                command=lambda sk=slot_key: self._start_snip([sk]),
            ).pack(side="left", padx=2)
            tk.Button(
                ops, text="標記為牌面...", bg=BG_ELEVATED, fg=ACCENT_BLUE,
                relief="flat", padx=7, pady=3, cursor="hand2", font=(FONT_FAMILY, 8, "bold"),
                command=lambda sk=slot_key: self._label_slot_as_card(sk),
            ).pack(side="left", padx=2)
            tk.Button(
                ops, text="標記空槽位", bg=BG_ELEVATED, fg=TEXT_SECONDARY,
                relief="flat", padx=7, pady=3, cursor="hand2", font=(FONT_FAMILY, 8),
                command=lambda sk=slot_key: self._label_slot_empty(sk),
            ).pack(side="left", padx=2)

            self._row_widgets[slot_key] = {
                "coord_var": coord_var,
                "preview": preview_lbl,
                "res_var": res_var,
                "res_lbl": res_lbl,
            }

        # Footer Save / Close
        footer = tk.Frame(self, bg=BG_PANEL, padx=12, pady=10)
        footer.pack(fill="x")
        tk.Button(
            footer, text="💾 儲存並套用設定檔",
            bg=GREEN_EV, fg="#052E16", relief="flat", padx=16, pady=6,
            cursor="hand2", font=(FONT_FAMILY, 10, "bold"),
            command=self._save_and_close,
        ).pack(side="right")
        tk.Button(
            footer, text="關閉",
            bg=BG_CARD, fg=TEXT_SECONDARY, relief="flat", padx=12, pady=6,
            cursor="hand2", font=(FONT_FAMILY, 9),
            command=self.destroy,
        ).pack(side="right", padx=8)

    def _list_profile_names(self) -> List[str]:
        names = ["default"]
        if os.path.isdir(self._profiles_dir):
            for fn in sorted(os.listdir(self._profiles_dir)):
                if fn.endswith(".json"):
                    n = fn[:-5]
                    if n not in names:
                        names.append(n)
        if self._profile.name not in names:
            names.append(self._profile.name)
        return names

    def _on_switch_profile(self, _e=None) -> None:
        name = self._profile_var.get()
        self._profile = ReaderProfile.load(self._profiles_dir, name)
        self._matcher = TemplateMatcher(self._profile)
        self._hotkey_var.set(self._profile.hotkey)
        self._thresh_var.set(self._profile.confidence_threshold)
        self._live_patches.clear()
        self._refresh_rows_from_profile()

    def _create_new_profile(self) -> None:
        name = simpledialog.askstring(
            "新增讀牌設定檔", "輸入平台或設定檔名稱（例如 GGPoker、PokerStars）：", parent=self
        )
        if not name:
            return
        clean = "".join(ch for ch in name.strip() if ch.isalnum() or ch in ("_", "-"))
        if not clean:
            return
        self._profile = ReaderProfile(name=clean)
        self._matcher = TemplateMatcher(self._profile)
        self._profile_var.set(clean)
        self._prof_cb.configure(values=self._list_profile_names())
        self._live_patches.clear()
        self._refresh_rows_from_profile()

    def _refresh_rows_from_profile(self) -> None:
        nc, nr, ns = self._profile.template_stats()
        self._stats_var.set(f"已錄製：{nc} 張牌｜{nr}/13 點數｜{ns}/4 花色")

        for sk in SLOT_KEYS:
            rw = self._row_widgets[sk]
            reg = self._profile.regions.get(sk)
            if reg:
                rw["coord_var"].set(f"({reg.x}, {reg.y}) {reg.w}×{reg.h}")
            else:
                rw["coord_var"].set("尚未框選")

            patch = self._live_patches.get(sk)
            if patch is None:
                rw["preview"].configure(image="", text="無畫面")
                rw["res_var"].set("--")
                rw["res_lbl"].configure(fg=TEXT_SECONDARY)

    def _start_snip(self, slots: List[str]) -> None:
        # Hide dialog & parent temporarily so the target poker window is unobstructed
        top_win = self.master.winfo_toplevel()
        self.withdraw()
        top_win.withdraw()
        self.update()
        self.after(220, lambda: self._open_snip_overlay(slots, top_win))

    def _open_snip_overlay(self, slots: List[str], top_win: tk.Misc) -> None:
        try:
            shot, bounds = capture_full_virtual_screen()
        except Exception as exc:
            top_win.deiconify()
            self.deiconify()
            messagebox.showerror("螢幕擷取失敗", str(exc), parent=self)
            return

        def finish_snip(updated_regions: Dict[str, CardRegion]) -> None:
            top_win.deiconify()
            self.deiconify()
            self.lift()
            self._profile.regions = updated_regions
            self._refresh_rows_from_profile()
            self._capture_and_preview()

        ScreenSnipOverlay(
            self, shot, bounds, slots, self._profile.regions, finish_snip
        )

    def _capture_and_preview(self) -> None:
        self._profile.confidence_threshold = float(self._thresh_var.get())
        if not self._profile.regions:
            messagebox.showinfo("提示", "請先框選至少一個牌位區域。", parent=self)
            return

        captured: Dict[str, np.ndarray] = {}
        for sk, reg in self._profile.regions.items():
            try:
                patch = capture_region(reg.x, reg.y, reg.w, reg.h)
                captured[sk] = patch
                self._live_patches[sk] = patch
            except Exception as exc:
                self._row_widgets[sk]["res_var"].set(f"擷取失敗: {exc}")

        results = self._matcher.match_all(captured)
        for sk in SLOT_KEYS:
            rw = self._row_widgets[sk]
            patch = self._live_patches.get(sk)
            if patch is not None:
                thumb = _fit_preview(patch)
                photo = numpy_rgb_to_photoimage(thumb)
                self._preview_photos[sk] = photo
                rw["preview"].configure(image=photo, text="")

            res = results.get(sk)
            if res is None:
                rw["res_var"].set("--")
                rw["res_lbl"].configure(fg=TEXT_SECONDARY)
            elif res.method == "empty":
                rw["res_var"].set("空槽位 (Empty)")
                rw["res_lbl"].configure(fg=TEXT_MUTED)
            elif res.card is not None:
                rw["res_var"].set(f"{card_to_pretty(res.card)} ({res.confidence*100:.0f}% {res.method})")
                rw["res_lbl"].configure(fg=GREEN_EV)
            else:
                rw["res_var"].set(f"未辨識 ({res.confidence*100:.0f}%)")
                rw["res_lbl"].configure(fg=ACCENT_GOLD)

    def _label_slot_as_card(self, slot_key: str) -> None:
        if slot_key not in self._live_patches:
            self._capture_and_preview()
        patch = self._live_patches.get(slot_key)
        if patch is None:
            messagebox.showinfo("提示", f"請先框選並擷取「{SLOT_LABELS_ZH[slot_key]}」畫面。", parent=self)
            return

        def on_pick(card: Optional[int]) -> None:
            if card is None:
                return
            self._matcher.record_sample(slot_key, patch, card_to_str(card), is_empty=False)
            self._refresh_rows_from_profile()
            self._capture_and_preview()

        CardPickerDialog(
            self,
            title=f"將目前【{SLOT_LABELS_ZH[slot_key]}】畫面錄製為哪張牌？",
            used_cards=set(),
            current_card=None,
            four_color=self._four_color,
            on_select=on_pick,
        )

    def _label_slot_empty(self, slot_key: str) -> None:
        if slot_key not in self._live_patches:
            self._capture_and_preview()
        patch = self._live_patches.get(slot_key)
        if patch is None:
            return
        self._matcher.record_sample(slot_key, patch, None, is_empty=True)
        self._refresh_rows_from_profile()
        self._capture_and_preview()

    def _clear_templates(self) -> None:
        if not messagebox.askyesno("確認清空", "確定要清除此設定檔所有已錄製的牌面樣板嗎？（框選座標會保留）", parent=self):
            return
        self._profile.card_templates.clear()
        self._profile.rank_templates.clear()
        self._profile.suit_templates.clear()
        self._profile.empty_templates.clear()
        self._refresh_rows_from_profile()

    def _save_and_close(self) -> None:
        self._profile.hotkey = self._hotkey_var.get()
        self._profile.confidence_threshold = float(self._thresh_var.get())
        self._profile.save(self._profiles_dir)
        self._on_saved(self._profile)
        self.destroy()

    def _center_on_parent(self, parent: tk.Widget) -> None:
        self.update_idletasks()
        top = parent.winfo_toplevel()
        px = top.winfo_rootx() + (top.winfo_width() - self.winfo_width()) // 2
        py = top.winfo_rooty() + (top.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(20, px)}+{max(20, py)}")
