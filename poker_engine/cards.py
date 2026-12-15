"""Card encoding, formatting, and hand category definitions."""

from enum import IntEnum
from typing import Iterable, List, Tuple

RANK_CHARS = "23456789TJQKA"
SUIT_CHARS = "shdc"

RANK_DISPLAY = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]
SUIT_SYMBOLS = {0: "♠", 1: "♥", 2: "♦", 3: "♣"}
SUIT_NAMES_ZH = {0: "黑桃", 1: "紅心", 2: "方塊", 3: "梅花"}

ALL_CARDS: Tuple[int, ...] = tuple(range(52))


class HandCategory(IntEnum):
    """Standard 5-card poker hand categories ordered from weakest to strongest."""

    HIGH_CARD = 0
    ONE_PAIR = 1
    TWO_PAIR = 2
    THREE_OF_A_KIND = 3
    STRAIGHT = 4
    FLUSH = 5
    FULL_HOUSE = 6
    FOUR_OF_A_KIND = 7
    STRAIGHT_FLUSH = 8


HAND_CATEGORY_NAMES_ZH = {
    HandCategory.HIGH_CARD: "高牌",
    HandCategory.ONE_PAIR: "一對",
    HandCategory.TWO_PAIR: "兩對",
    HandCategory.THREE_OF_A_KIND: "三條",
    HandCategory.STRAIGHT: "順子",
    HandCategory.FLUSH: "同花",
    HandCategory.FULL_HOUSE: "葫蘆",
    HandCategory.FOUR_OF_A_KIND: "鐵支 (四條)",
    HandCategory.STRAIGHT_FLUSH: "同花順",
}


def make_card(rank: int, suit: int) -> int:
    """Encode rank (0..12) and suit (0..3) into an integer 0..51."""
    if not (0 <= rank <= 12 and 0 <= suit <= 3):
        raise ValueError(f"Invalid rank/suit: rank={rank}, suit={suit}")
    return (rank << 2) | suit


def card_rank(card: int) -> int:
    """Return rank index 0..12 (2..A) for an encoded card."""
    return card >> 2


def card_suit(card: int) -> int:
    """Return suit index 0..3 (s, h, d, c) for an encoded card."""
    return card & 3


def card_from_str(text: str) -> int:
    """Parse strings like 'As', 'Kh', 'Td', '2c', or '10h' into card int."""
    s = text.strip()
    if len(s) == 3 and s[:2] == "10":
        r_ch, s_ch = "T", s[2].lower()
    elif len(s) == 2:
        r_ch, s_ch = s[0].upper(), s[1].lower()
    else:
        raise ValueError(f"Invalid card string: {text!r}")

    rank = RANK_CHARS.find(r_ch)
    suit = SUIT_CHARS.find(s_ch)
    if rank < 0 or suit < 0:
        raise ValueError(f"Invalid card string: {text!r}")
    return (rank << 2) | suit


def card_to_str(card: int) -> str:
    """Format encoded card as two-character ASCII string like 'As'."""
    return f"{RANK_CHARS[card >> 2]}{SUIT_CHARS[card & 3]}"


def card_to_pretty(card: int) -> str:
    """Format encoded card with Unicode suit symbol like 'A♠' or '10♥'."""
    return f"{RANK_DISPLAY[card >> 2]}{SUIT_SYMBOLS[card & 3]}"


def parse_cards(text: str) -> List[int]:
    """Parse space-separated or concatenated card tokens like 'As Kh' or 'AsKh'."""
    cleaned = text.strip()
    if not cleaned:
        return []
    tokens = cleaned.split()
    if len(tokens) == 1 and len(cleaned) >= 4 and len(cleaned) % 2 == 0 and "10" not in cleaned:
        tokens = [cleaned[i : i + 2] for i in range(0, len(cleaned), 2)]
    cards = [card_from_str(tok) for tok in tokens]
    if len(set(cards)) != len(cards):
        raise ValueError(f"Duplicate cards detected in {text!r}")
    return cards


def format_cards(cards: Iterable[int], pretty: bool = True) -> str:
    """Format a sequence of cards into a readable string."""
    fn = card_to_pretty if pretty else card_to_str
    return " ".join(fn(c) for c in cards)
