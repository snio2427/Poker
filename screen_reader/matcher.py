"""Numpy-based template matching for playing cards (exact + Rank/Suit split)."""

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

import numpy as np

from poker_engine.cards import card_from_str, card_to_str

from .profile import ReaderProfile

NORM_W = 36
NORM_H = 48
_RANK_SPLIT_Y = 25  # Upper 25px = Rank area, Lower 23px = Suit area


@dataclass
class CardMatchResult:
    """Recognition result for a single card region."""

    slot_key: str
    card: Optional[int]
    card_str: Optional[str]
    confidence: float
    method: str  # "exact", "rank+suit", "empty", "unknown"


def _resize_nn(img: np.ndarray, target_h: int, target_w: int) -> np.ndarray:
    """Fast bilinear/nearest resize using pure numpy indexing."""
    src_h, src_w = img.shape[:2]
    if src_h == target_h and src_w == target_w:
        return img.astype(np.float32)
    y_idx = np.clip(
        (np.arange(target_h) * (src_h / target_h)).astype(np.int32), 0, src_h - 1
    )
    x_idx = np.clip(
        (np.arange(target_w) * (src_w / target_w)).astype(np.int32), 0, src_w - 1
    )
    return img[np.ix_(y_idx, x_idx)].astype(np.float32)


def normalize_patch(rgb_img: np.ndarray) -> np.ndarray:
    """Resize an RGB image patch to canonical (NORM_H, NORM_W, 3) float32 [0..1]."""
    resized = _resize_nn(rgb_img, NORM_H, NORM_W)
    if resized.max() > 1.5:
        resized = resized / 255.0
    return np.clip(resized, 0.0, 1.0).astype(np.float32)


def _to_gray(patch_rgb: np.ndarray) -> np.ndarray:
    return (
        0.299 * patch_rgb[:, :, 0]
        + 0.587 * patch_rgb[:, :, 1]
        + 0.114 * patch_rgb[:, :, 2]
    )


def _ncc_score(a: np.ndarray, b: np.ndarray) -> float:
    """Zero-mean normalized cross-correlation in [-1, 1]."""
    af = a.reshape(-1)
    bf = b.reshape(-1)
    am = af - af.mean()
    bm = bf - bf.mean()
    denom = float(np.sqrt(np.dot(am, am) * np.dot(bm, bm)))
    if denom < 1e-6:
        # Both flat patches -> compare mean brightness similarity
        return float(1.0 - min(1.0, abs(float(af.mean() - bf.mean()))))
    return float(np.dot(am, bm) / denom)


def _color_similarity(a_rgb: np.ndarray, b_rgb: np.ndarray) -> float:
    """Color closeness score in [0, 1] using mean RGB & dominant non-white tint."""
    diff = float(np.mean(np.abs(a_rgb - b_rgb)))
    return max(0.0, 1.0 - diff * 1.8)


class TemplateMatcher:
    """Matches captured card regions against a ReaderProfile's recorded templates."""

    def __init__(self, profile: ReaderProfile):
        self.profile = profile

    def record_sample(
        self,
        slot_key: str,
        rgb_patch: np.ndarray,
        label: Optional[str],
        is_empty: bool = False,
    ) -> None:
        """Record a labeled card (e.g. 'As') or empty slot sample into profile."""
        norm = normalize_patch(rgb_patch)
        if is_empty:
            self.profile.empty_templates[slot_key] = norm
            return

        if not label:
            return
        card = card_from_str(label)
        canonical = card_to_str(card)
        rank_ch = canonical[0]
        suit_ch = canonical[1]

        # 1. Exact full card template
        self.profile.card_templates[canonical] = norm

        # 2. Split Rank (upper) and Suit (lower) templates for combinatorial matching
        gray = _to_gray(norm)
        self.profile.rank_templates[rank_ch] = gray[:_RANK_SPLIT_Y, :]
        self.profile.suit_templates[suit_ch] = norm[_RANK_SPLIT_Y:, :, :]

    def match_slot(self, slot_key: str, rgb_patch: np.ndarray) -> CardMatchResult:
        """Recognize the card in a single captured patch."""
        norm = normalize_patch(rgb_patch)
        gray = _to_gray(norm)

        # 0. Check if slot matches an explicitly recorded empty slot or has near-zero variance
        if slot_key in self.profile.empty_templates:
            emp_tpl = self.profile.empty_templates[slot_key]
            emp_ncc = _ncc_score(norm, emp_tpl)
            emp_col = _color_similarity(norm, emp_tpl)
            if 0.65 * emp_ncc + 0.35 * emp_col >= 0.90:
                return CardMatchResult(slot_key, None, None, 0.95, "empty")

        if float(gray.std()) < 0.045:
            return CardMatchResult(slot_key, None, None, 0.90, "empty")

        # 1. Exact full-card template match
        best_exact_label: Optional[str] = None
        best_exact_score = -1.0
        for label, tpl in self.profile.card_templates.items():
            shape = _ncc_score(gray, _to_gray(tpl))
            col = _color_similarity(norm, tpl)
            score = 0.72 * shape + 0.28 * col
            if score > best_exact_score:
                best_exact_score = score
                best_exact_label = label

        if (
            best_exact_label is not None
            and best_exact_score >= max(0.86, self.profile.confidence_threshold)
        ):
            card = card_from_str(best_exact_label)
            return CardMatchResult(
                slot_key, card, best_exact_label, best_exact_score, "exact"
            )

        # 2. Combinatorial Rank + Suit match (allows recognizing unseen combinations!)
        best_rank: Optional[str] = None
        best_rank_score = -1.0
        upper_gray = gray[:_RANK_SPLIT_Y, :]
        for r_ch, r_tpl in self.profile.rank_templates.items():
            sc = _ncc_score(upper_gray, r_tpl)
            if sc > best_rank_score:
                best_rank_score = sc
                best_rank = r_ch

        best_suit: Optional[str] = None
        best_suit_score = -1.0
        lower_rgb = norm[_RANK_SPLIT_Y:, :, :]
        lower_gray = gray[_RANK_SPLIT_Y:, :]
        for s_ch, s_tpl in self.profile.suit_templates.items():
            shape = _ncc_score(lower_gray, _to_gray(s_tpl))
            col = _color_similarity(lower_rgb, s_tpl)
            sc = 0.68 * shape + 0.32 * col
            if sc > best_suit_score:
                best_suit_score = sc
                best_suit = s_ch

        if best_rank is not None and best_suit is not None:
            combo_score = 0.55 * best_rank_score + 0.45 * best_suit_score
            if combo_score >= self.profile.confidence_threshold:
                combo_label = f"{best_rank}{best_suit}"
                card = card_from_str(combo_label)
                return CardMatchResult(
                    slot_key, card, combo_label, combo_score, "rank+suit"
                )

        # Fall back to exact match if above threshold even if < 0.86
        if (
            best_exact_label is not None
            and best_exact_score >= self.profile.confidence_threshold
        ):
            card = card_from_str(best_exact_label)
            return CardMatchResult(
                slot_key, card, best_exact_label, best_exact_score, "exact"
            )

        conf = max(0.0, best_exact_score)
        return CardMatchResult(slot_key, None, None, conf, "unknown")

    def match_all(
        self, captured_patches: Dict[str, np.ndarray]
    ) -> Dict[str, CardMatchResult]:
        """Match all slots while preventing duplicate card assignment across slots."""
        raw_results = {
            slot: self.match_slot(slot, patch)
            for slot, patch in captured_patches.items()
        }
        # Deduplicate: if two slots match the same card, keep higher-confidence one
        seen_cards: Dict[int, str] = {}
        ordered = sorted(
            raw_results.items(), key=lambda kv: kv[1].confidence, reverse=True
        )
        for slot, res in ordered:
            if res.card is None:
                continue
            if res.card in seen_cards:
                raw_results[slot] = CardMatchResult(
                    slot, None, None, res.confidence, "unknown"
                )
            else:
                seen_cards[res.card] = slot
        return raw_results
