"""Unit tests for screen card template matching, Rank+Suit generalization, and profile persistence."""

import tempfile
import tkinter as tk
import unittest

import numpy as np

from poker_engine.cards import card_from_str
from screen_reader import CardRegion, ReaderProfile, TemplateMatcher
from ui.calibration_dialog import CalibrationDialog


def _make_synthetic_card_patch(rank_ch: str, suit_ch: str) -> np.ndarray:
    """Create a deterministic synthetic (48x36x3) card-corner RGB patch for testing."""
    img = np.full((48, 36, 3), 245, dtype=np.uint8)  # Off-white card face
    suit_colors = {
        "s": (20, 20, 30),
        "h": (220, 30, 30),
        "d": (30, 90, 230),
        "c": (25, 160, 50),
    }
    col = suit_colors[suit_ch]

    # Distinct deterministic rank pattern in upper half (rows 4..20)
    r_seed = ord(rank_ch)
    for idx in range(5):
        y = 5 + ((r_seed * (idx + 3)) % 14)
        x = 6 + ((r_seed * (idx + 7)) % 18)
        img[y : y + 3, x : x + 6] = col

    # Distinct deterministic suit pattern in lower half (rows 27..44)
    s_idx = "shdc".index(suit_ch)
    if s_idx == 0:  # Spade-like triangle + stem
        img[29:37, 14:22] = col
        img[37:42, 16:20] = col
    elif s_idx == 1:  # Heart-like twin lobes
        img[29:35, 10:17] = col
        img[29:35, 19:26] = col
        img[35:41, 14:22] = col
    elif s_idx == 2:  # Diamond-like center block
        img[30:40, 13:23] = col
    else:  # Club-like wide pattern
        img[29:35, 14:22] = col
        img[35:40, 9:27] = col

    return img


class TestScreenReader(unittest.TestCase):
    def test_exact_and_combinatorial_rank_suit_recognition(self):
        profile = ReaderProfile(name="test_prof", confidence_threshold=0.72)
        matcher = TemplateMatcher(profile)

        # Record ONLY As and Kh (never Ah or Ks!)
        matcher.record_sample("hero_0", _make_synthetic_card_patch("A", "s"), "As")
        matcher.record_sample("hero_1", _make_synthetic_card_patch("K", "h"), "Kh")

        # Now test unseen Ah and Ks via Rank+Suit split matching!
        res_ah = matcher.match_slot("board_0", _make_synthetic_card_patch("A", "h"))
        res_ks = matcher.match_slot("board_1", _make_synthetic_card_patch("K", "s"))

        self.assertEqual(res_ah.card, card_from_str("Ah"))
        self.assertEqual(res_ah.method, "rank+suit")
        self.assertEqual(res_ks.card, card_from_str("Ks"))
        self.assertEqual(res_ks.method, "rank+suit")

    def test_empty_slot_and_deduplication(self):
        profile = ReaderProfile(name="test_empty")
        matcher = TemplateMatcher(profile)
        matcher.record_sample("hero_0", _make_synthetic_card_patch("Q", "d"), "Qd")

        # Record felt empty patch on board_3
        felt = np.full((48, 36, 3), (20, 83, 45), dtype=np.uint8)
        matcher.record_sample("board_3", felt, None, is_empty=True)

        # Duplicate Qd on two slots should only keep highest-confidence slot
        matches = matcher.match_all(
            {
                "hero_0": _make_synthetic_card_patch("Q", "d"),
                "board_0": _make_synthetic_card_patch("Q", "d"),
                "board_3": felt,
            }
        )
        self.assertEqual(matches["board_3"].method, "empty")
        assigned = [r.card for r in matches.values() if r.card is not None]
        self.assertEqual(len(assigned), 1)
        self.assertEqual(assigned[0], card_from_str("Qd"))

    def test_profile_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            prof = ReaderProfile(name="gg_6max", hotkey="F10", confidence_threshold=0.78)
            prof.regions["hero_0"] = CardRegion(100, 200, 40, 56)
            matcher = TemplateMatcher(prof)
            matcher.record_sample("hero_0", _make_synthetic_card_patch("T", "c"), "Tc")
            prof.save(tmpdir)

            loaded = ReaderProfile.load(tmpdir, "gg_6max")
            self.assertEqual(loaded.hotkey, "F10")
            self.assertAlmostEqual(loaded.confidence_threshold, 0.78)
            self.assertIn("hero_0", loaded.regions)
            self.assertEqual(loaded.regions["hero_0"].x, 100)
            self.assertIn("Tc", loaded.card_templates)
            self.assertIn("T", loaded.rank_templates)
            self.assertIn("c", loaded.suit_templates)

            m2 = TemplateMatcher(loaded)
            res = m2.match_slot("hero_0", _make_synthetic_card_patch("T", "c"))
            self.assertEqual(res.card, card_from_str("Tc"))

    def test_calibration_dialog_opens_and_closes(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
            return
        root.withdraw()
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                prof = ReaderProfile(name="ui_test")
                dlg = CalibrationDialog(
                    root,
                    profiles_dir=tmpdir,
                    current_profile=prof,
                    four_color=True,
                    on_profile_saved=lambda _p: None,
                )
                root.update()
                dlg.destroy()
                root.update()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
