"""Calibration profile storage for screen regions and card templates."""

import json
import os
from dataclasses import asdict, dataclass, field
from typing import Dict, Optional, Tuple

import numpy as np

SLOT_KEYS: Tuple[str, ...] = (
    "hero_0",
    "hero_1",
    "board_0",
    "board_1",
    "board_2",
    "board_3",
    "board_4",
)

SLOT_LABELS_ZH: Dict[str, str] = {
    "hero_0": "Hero 手牌 #1",
    "hero_1": "Hero 手牌 #2",
    "board_0": "翻牌 F1",
    "board_1": "翻牌 F2",
    "board_2": "翻牌 F3",
    "board_3": "轉牌 Turn",
    "board_4": "河牌 River",
}


@dataclass
class CardRegion:
    """Screen coordinates of a single card recognition box."""

    x: int
    y: int
    w: int
    h: int


@dataclass
class ReaderProfile:
    """Persisted calibration profile (regions + recorded templates)."""

    name: str = "default"
    hotkey: str = "F9"
    confidence_threshold: float = 0.72
    regions: Dict[str, CardRegion] = field(default_factory=dict)
    # Template arrays stored in parallel .npz:
    # card_templates: {"As": (H, W, 3) float32, ...}
    # rank_templates: {"A": (Hr, W, 1) float32, ...}
    # suit_templates: {"s": (Hs, W, 3) float32, ...}
    # empty_templates: {"board_0": (H, W, 3) float32, ...}
    card_templates: Dict[str, np.ndarray] = field(default_factory=dict)
    rank_templates: Dict[str, np.ndarray] = field(default_factory=dict)
    suit_templates: Dict[str, np.ndarray] = field(default_factory=dict)
    empty_templates: Dict[str, np.ndarray] = field(default_factory=dict)

    def save(self, directory: str) -> str:
        """Save regions JSON and template arrays NPZ into `directory`."""
        os.makedirs(directory, exist_ok=True)
        json_path = os.path.join(directory, f"{self.name}.json")
        npz_path = os.path.join(directory, f"{self.name}_templates.npz")

        payload = {
            "name": self.name,
            "hotkey": self.hotkey,
            "confidence_threshold": self.confidence_threshold,
            "regions": {k: asdict(v) for k, v in self.regions.items()},
        }
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

        arrays: Dict[str, np.ndarray] = {}
        for k, arr in self.card_templates.items():
            arrays[f"card__{k}"] = arr.astype(np.float32)
        for k, arr in self.rank_templates.items():
            arrays[f"rank__{k}"] = arr.astype(np.float32)
        for k, arr in self.suit_templates.items():
            arrays[f"suit__{k}"] = arr.astype(np.float32)
        for k, arr in self.empty_templates.items():
            arrays[f"empty__{k}"] = arr.astype(np.float32)

        np.savez_compressed(npz_path, **arrays)
        return json_path

    @classmethod
    def load(cls, directory: str, name: str = "default") -> "ReaderProfile":
        """Load profile from disk if present, otherwise return empty profile."""
        json_path = os.path.join(directory, f"{name}.json")
        npz_path = os.path.join(directory, f"{name}_templates.npz")

        if not os.path.exists(json_path):
            return cls(name=name)

        with open(json_path, "r", encoding="utf-8") as f:
            payload = json.load(f)

        regions = {
            k: CardRegion(**v) for k, v in payload.get("regions", {}).items()
        }
        profile = cls(
            name=payload.get("name", name),
            hotkey=payload.get("hotkey", "F9"),
            confidence_threshold=float(payload.get("confidence_threshold", 0.72)),
            regions=regions,
        )

        if os.path.exists(npz_path):
            with np.load(npz_path) as data:
                for key in data.files:
                    arr = data[key].astype(np.float32)
                    if key.startswith("card__"):
                        profile.card_templates[key[6:]] = arr
                    elif key.startswith("rank__"):
                        profile.rank_templates[key[6:]] = arr
                    elif key.startswith("suit__"):
                        profile.suit_templates[key[6:]] = arr
                    elif key.startswith("empty__"):
                        profile.empty_templates[key[7:]] = arr

        return profile

    def template_stats(self) -> Tuple[int, int, int]:
        """Return (num_cards, num_ranks, num_suits) currently recorded."""
        return (
            len(self.card_templates),
            len(self.rank_templates),
            len(self.suit_templates),
        )
