"""Windows screen capture and template-matching card recognition package."""

from .capture import (
    HotKeyWatcher,
    capture_full_virtual_screen,
    capture_region,
    get_virtual_screen_bounds,
)
from .matcher import CardMatchResult, TemplateMatcher, normalize_patch
from .profile import CardRegion, ReaderProfile, SLOT_KEYS, SLOT_LABELS_ZH

__all__ = [
    "CardMatchResult",
    "CardRegion",
    "HotKeyWatcher",
    "ReaderProfile",
    "SLOT_KEYS",
    "SLOT_LABELS_ZH",
    "TemplateMatcher",
    "capture_full_virtual_screen",
    "capture_region",
    "get_virtual_screen_bounds",
    "normalize_patch",
]
