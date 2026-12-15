"""Fast bitmask-based 5/6/7-card Texas Hold'em hand evaluator."""

from itertools import combinations
from typing import Iterable, Tuple

from .cards import HandCategory

# Precomputed lookup tables over all 13-bit rank masks (0..8191)
_TABLE_SIZE = 1 << 13

HIGHEST_BIT: Tuple[int, ...] = tuple(
    (m.bit_length() - 1) if m else -1 for m in range(_TABLE_SIZE)
)


def _compute_straight_high(mask: int) -> int:
    """Return high card index (12=A .. 3=5-high wheel) or -1 if no straight."""
    for high in range(12, 3, -1):
        seq = 0b11111 << (high - 4)
        if (mask & seq) == seq:
            return high
    # Wheel straight: A-2-3-4-5 -> bits 12, 3, 2, 1, 0
    if (mask & 0b1000000001111) == 0b1000000001111:
        return 3
    return -1


def _top_k_score(mask: int, k: int) -> int:
    """Pack up to top-k set bit indices (4 bits each) from highest to lowest."""
    score = 0
    rem = mask
    for _ in range(k):
        if rem == 0:
            score <<= 4
            continue
        hi = rem.bit_length() - 1
        score = (score << 4) | hi
        rem ^= 1 << hi
    return score


STRAIGHT_HIGH: Tuple[int, ...] = tuple(
    _compute_straight_high(m) for m in range(_TABLE_SIZE)
)
TOP2_SCORE: Tuple[int, ...] = tuple(_top_k_score(m, 2) for m in range(_TABLE_SIZE))
TOP3_SCORE: Tuple[int, ...] = tuple(_top_k_score(m, 3) for m in range(_TABLE_SIZE))
TOP5_SCORE: Tuple[int, ...] = tuple(_top_k_score(m, 5) for m in range(_TABLE_SIZE))

_CAT_SHIFT = 20


def score_category(score: int) -> HandCategory:
    """Extract HandCategory from an evaluated integer hand score."""
    return HandCategory(score >> _CAT_SHIFT)


def evaluate_cards(cards: Iterable[int]) -> int:
    """Evaluate 5, 6, or 7 cards into a comparable 24-bit integer score.

    Higher score strictly means a stronger poker hand.
    """
    s0 = s1 = s2 = s3 = 0
    count = 0
    for c in cards:
        bit = 1 << (c >> 2)
        suit = c & 3
        if suit == 0:
            s0 |= bit
        elif suit == 1:
            s1 |= bit
        elif suit == 2:
            s2 |= bit
        else:
            s3 |= bit
        count += 1

    if count < 5 or count > 7:
        raise ValueError(f"Expected 5 to 7 cards, got {count}")

    # 1. Flush / Straight Flush (at most one suit can have >= 5 cards in <= 7 cards)
    for sm in (s0, s1, s2, s3):
        if sm.bit_count() >= 5:
            sf = STRAIGHT_HIGH[sm]
            if sf >= 0:
                return (8 << _CAT_SHIFT) | sf
            return (5 << _CAT_SHIFT) | TOP5_SCORE[sm]

    all_ranks = s0 | s1 | s2 | s3

    # 2. Four of a kind
    quads = s0 & s1 & s2 & s3
    if quads:
        q_rank = HIGHEST_BIT[quads]
        kicker = HIGHEST_BIT[all_ranks ^ quads]
        return (7 << _CAT_SHIFT) | (q_rank << 4) | kicker

    # 3. Multiplicity masks (quads == 0 guaranteed here)
    at_least_2 = (s0 & s1) | (s0 & s2) | (s0 & s3) | (s1 & s2) | (s1 & s3) | (s2 & s3)
    odd = s0 ^ s1 ^ s2 ^ s3
    exact_3 = odd & at_least_2
    exact_2 = at_least_2 & ~exact_3

    # 4. Full House
    if exact_3:
        t1 = HIGHEST_BIT[exact_3]
        pair_candidates = (exact_3 ^ (1 << t1)) | exact_2
        if pair_candidates:
            p_rank = HIGHEST_BIT[pair_candidates]
            return (6 << _CAT_SHIFT) | (t1 << 4) | p_rank

    # 5. Straight
    st = STRAIGHT_HIGH[all_ranks]
    if st >= 0:
        return (4 << _CAT_SHIFT) | st

    # 6. Three of a kind
    if exact_3:
        t1 = HIGHEST_BIT[exact_3]
        exact_1 = odd & ~exact_3
        return (3 << _CAT_SHIFT) | (t1 << 8) | TOP2_SCORE[exact_1]

    # 7. Two Pair / One Pair
    if exact_2:
        p1 = HIGHEST_BIT[exact_2]
        rem_pairs = exact_2 ^ (1 << p1)
        if rem_pairs:
            p2 = HIGHEST_BIT[rem_pairs]
            kicker = HIGHEST_BIT[all_ranks ^ (1 << p1) ^ (1 << p2)]
            return (2 << _CAT_SHIFT) | (p1 << 8) | (p2 << 4) | kicker
        exact_1 = odd
        return (1 << _CAT_SHIFT) | (p1 << 12) | TOP3_SCORE[exact_1]

    # 8. High Card
    return TOP5_SCORE[all_ranks]


def evaluate_5cards(cards: Iterable[int]) -> int:
    """Reference 5-card hand evaluator (used for verification and small tests)."""
    card_list = tuple(cards)
    if len(card_list) != 5:
        raise ValueError(f"Expected 5 cards, got {len(card_list)}")
    return evaluate_cards(card_list)


def evaluate_7cards_bruteforce(cards: Iterable[int]) -> int:
    """Brute-force 7-card evaluation across all 21 5-card subsets (test oracle)."""
    card_list = tuple(cards)
    return max(evaluate_5cards(comb) for comb in combinations(card_list, 5))
