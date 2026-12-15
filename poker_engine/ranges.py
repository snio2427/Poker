"""169 canonical starting hand ranges, presets, and combo expansion."""

from dataclasses import dataclass
from typing import Dict, Iterable, List, Sequence, Set, Tuple

from .cards import RANK_CHARS

# Ranks ordered A..2 for canonical 13x13 matrix display (row 0 = A, col 0 = A)
MATRIX_RANKS = "AKQJT98765432"
RANK_TO_CHAR = {i: RANK_CHARS[i] for i in range(13)}
CHAR_TO_RANK = {RANK_CHARS[i]: i for i in range(13)}


def canonical_hand_name(row: int, col: int) -> str:
    """Return canonical hand string at (row, col) in 13x13 grid (0='A' .. 12='2')."""
    r1 = MATRIX_RANKS[row]
    r2 = MATRIX_RANKS[col]
    if row == col:
        return f"{r1}{r2}"
    if row < col:
        return f"{r1}{r2}s"
    return f"{r2}{r1}o"


CANONICAL_HANDS: Tuple[str, ...] = tuple(
    canonical_hand_name(r, c) for r in range(13) for c in range(13)
)


# Sklansky-Malmuth / modern 6-max equity strength ordering of all 169 hands
# (strongest -> weakest) for smooth Top-X% range selection & continuing-range narrowing.
HAND_RANKING_169: Tuple[str, ...] = (
    "AA", "KK", "QQ", "JJ", "AKs", "TT", "AQs", "AJs", "KQs", "AKo",
    "99", "ATs", "KJs", "QJs", "JTs", "AQo", "88", "KTs", "QTs", "A9s",
    "AJo", "KQo", "T9s", "77", "A8s", "K9s", "Q9s", "J9s", "A5s", "ATo",
    "KJo", "98s", "A7s", "A4s", "66", "QJo", "K8s", "A6s", "A3s", "T8s",
    "87s", "KTo", "J8s", "Q8s", "A2s", "55", "97s", "JTo", "QTo", "K7s",
    "76s", "K6s", "A9o", "T7s", "86s", "K5s", "44", "65s", "Q7s", "J7s",
    "K4s", "K9o", "Q9o", "A8o", "54s", "96s", "T9o", "K3s", "75s", "33",
    "Q6s", "J9o", "K2s", "64s", "A5o", "A7o", "Q5s", "85s", "22", "T6s",
    "Q4s", "53s", "A4o", "98o", "J6s", "74s", "A6o", "Q3s", "43s", "J5s",
    "87o", "A3o", "T8o", "Q2s", "63s", "95s", "J4s", "A2o", "52s", "K8o",
    "J3s", "84s", "76o", "J2s", "T5s", "Q8o", "J8o", "97o", "42s", "73s",
    "K7o", "T4s", "65o", "T3s", "62s", "86o", "94s", "K6o", "T2s", "32s",
    "54o", "93s", "K5o", "92s", "75o", "83s", "T7o", "96o", "K4o", "Q7o",
    "82s", "64o", "J7o", "K3o", "Q6o", "72s", "85o", "53o", "K2o", "Q5o",
    "T6o", "74o", "Q4o", "43o", "J6o", "63o", "95o", "Q3o", "52o", "J5o",
    "84o", "Q2o", "J4o", "42o", "T5o", "73o", "J3o", "94o", "62o", "T4o",
    "J2o", "32o", "83o", "T3o", "93o", "72o", "T2o", "92o", "82o",
)

_HAND_STRENGTH_INDEX: Dict[str, int] = {
    hand: idx for idx, hand in enumerate(HAND_RANKING_169)
}


def combo_count_for_hand(hand: str) -> int:
    """Return number of raw combos for a canonical hand (6 pairs, 4 suited, 12 offsuit)."""
    if len(hand) == 2:
        return 6
    return 4 if hand[2] == "s" else 12


def top_percent_matrix(pct: float) -> Tuple[str, ...]:
    """Return canonical hands covering approximately the top `pct` (0..100) of combos."""
    if pct <= 0:
        return ()
    if pct >= 100:
        return CANONICAL_HANDS
    target_combos = 1326.0 * (pct / 100.0)
    acc = 0
    selected: List[str] = []
    for hand in HAND_RANKING_169:
        selected.append(hand)
        acc += combo_count_for_hand(hand)
        if acc >= target_combos:
            break
    return tuple(selected)


@dataclass(frozen=True)
class RangePreset:
    key: str
    name_zh: str
    description: str
    default_fold_to_bet: float  # Baseline fold frequency (%) facing standard 66% pot bet
    hands: Tuple[str, ...]


RANGE_PRESETS: Dict[str, RangePreset] = {
    "ANY": RangePreset(
        key="ANY",
        name_zh="隨機手牌 (100%)",
        description="所有 1326 種起手牌組合，適合測試理論勝率基準。",
        default_fold_to_bet=42.0,
        hands=CANONICAL_HANDS,
    ),
    "FISH": RangePreset(
        key="FISH",
        name_zh="跟注站 / 鬆弱 (~45%)",
        description="經常跟注進入翻牌、棄牌率較低（較黏池）。",
        default_fold_to_bet=28.0,
        hands=top_percent_matrix(45.0),
    ),
    "LAG": RangePreset(
        key="LAG",
        name_zh="鬆兇型 LAG (~28%)",
        description="寬開池範圍，翻後常持續施壓與混合半詐唬。",
        default_fold_to_bet=44.0,
        hands=top_percent_matrix(28.0),
    ),
    "TAG": RangePreset(
        key="TAG",
        name_zh="緊兇型 TAG (~18%)",
        description="標準紮實常客範圍，高牌與同花連張為主。",
        default_fold_to_bet=48.0,
        hands=top_percent_matrix(18.0),
    ),
    "NIT": RangePreset(
        key="NIT",
        name_zh="極緊 / 岩石 (~9%)",
        description="僅以強對子與頂級高牌入池，面對重注較易棄牌（強牌除外）。",
        default_fold_to_bet=56.0,
        hands=top_percent_matrix(9.0),
    ),
    "THREE_BET": RangePreset(
        key="THREE_BET",
        name_zh="3-Bet 強範圍 (~7%)",
        description="JJ+、AK、AQs、部分同花A/K等極化或線性 3-Bet 範圍。",
        default_fold_to_bet=38.0,
        hands=(
            "AA", "KK", "QQ", "JJ", "TT", "99",
            "AKs", "AQs", "AJs", "ATs", "KQs", "KJs", "QJs", "A5s", "A4s",
            "AKo", "AQo",
        ),
    ),
}


def preset_range_matrix(key: str) -> Tuple[str, ...]:
    """Return tuple of canonical hands for a preset key."""
    preset = RANGE_PRESETS.get(key, RANGE_PRESETS["TAG"])
    return preset.hands


def hand_to_canonical(c1: int, c2: int) -> str:
    """Convert two integer cards into canonical hand string like 'AKs' or 'TT'."""
    r1, s1 = c1 >> 2, c1 & 3
    r2, s2 = c2 >> 2, c2 & 3
    if r1 == r2:
        ch = RANK_TO_CHAR[r1]
        return f"{ch}{ch}"
    if r1 < r2:
        r1, r2 = r2, r1
    suffix = "s" if s1 == s2 else "o"
    return f"{RANK_TO_CHAR[r1]}{RANK_TO_CHAR[r2]}{suffix}"


def combo_strength_percentile(c1: int, c2: int) -> float:
    """Return 0..100 percentile where 0 is AA (strongest) and 100 is weakest."""
    name = hand_to_canonical(c1, c2)
    idx = _HAND_STRENGTH_INDEX.get(name, 168)
    return (idx / 168.0) * 100.0


def expand_canonical_hand(hand: str) -> List[Tuple[int, int]]:
    """Expand one canonical hand name (e.g. 'AKs', 'QQ', 'AKo') into card pairs."""
    r1 = CHAR_TO_RANK[hand[0]]
    r2 = CHAR_TO_RANK[hand[1]]
    combos: List[Tuple[int, int]] = []
    if len(hand) == 2:
        for s1 in range(4):
            for s2 in range(s1 + 1, 4):
                combos.append(((r1 << 2) | s1, (r2 << 2) | s2))
    elif hand[2] == "s":
        for s in range(4):
            combos.append(((r1 << 2) | s, (r2 << 2) | s))
    else:
        for s1 in range(4):
            for s2 in range(4):
                if s1 != s2:
                    combos.append(((r1 << 2) | s1, (r2 << 2) | s2))
    return combos


def expand_range_combos(
    hands: Sequence[str], dead_cards: Iterable[int]
) -> List[Tuple[int, int]]:
    """Expand canonical range into concrete (c1, c2) combos excluding dead cards."""
    dead: Set[int] = set(dead_cards)
    result: List[Tuple[int, int]] = []
    seen = set()
    for h in hands:
        for c1, c2 in expand_canonical_hand(h):
            if c1 in dead or c2 in dead:
                continue
            key = (c1, c2) if c1 < c2 else (c2, c1)
            if key not in seen:
                seen.add(key)
                result.append(key)
    return result


def filter_continuing_range(
    combos: Sequence[Tuple[int, int]],
    board_cards: Sequence[int],
    continue_fraction: float,
    evaluate_fn,
) -> List[Tuple[int, int]]:
    """Keep the strongest `continue_fraction` (0..1) of combos on the given board.

    Used to model Villain's tighter calling range when Hero bets or raises.
    """
    if not combos:
        return []
    frac = max(0.05, min(1.0, continue_fraction))
    keep_n = max(1, int(round(len(combos) * frac)))
    if keep_n >= len(combos):
        return list(combos)

    if len(board_cards) >= 3:
        # Rank combos by current made hand strength + preflop strength tie-breaker
        # For Flop/Turn (<5 board cards), pad? Better: evaluate available cards if >=5,
        # else combine preflop percentile and pair/draw hits on board.
        if len(board_cards) == 5:
            scored = sorted(
                combos,
                key=lambda cb: (
                    evaluate_fn((cb[0], cb[1], *board_cards)),
                    -combo_strength_percentile(cb[0], cb[1]),
                ),
                reverse=True,
            )
            return scored[:keep_n]

        board_ranks = [c >> 2 for c in board_cards]
        board_suits = [c & 3 for c in board_cards]
        suit_counts = {s: board_suits.count(s) for s in range(4)}

        def board_heuristic(cb: Tuple[int, int]) -> float:
            c1, c2 = cb
            r1, s1 = c1 >> 2, c1 & 3
            r2, s2 = c2 >> 2, c2 & 3
            score = 100.0 - combo_strength_percentile(c1, c2)
            if r1 == r2:
                score += 65.0 + (r1 * 2.5)
                if r1 in board_ranks:
                    score += 120.0  # Set!
            if r1 in board_ranks:
                score += 55.0 + r1 * 1.5
            if r2 in board_ranks:
                score += 45.0 + r2 * 1.2
            if s1 == s2 and suit_counts[s1] >= 2:
                score += 38.0  # Flush draw or made flush
            elif suit_counts[s1] >= 3 or suit_counts[s2] >= 3:
                score += 18.0
            return score

        scored = sorted(combos, key=board_heuristic, reverse=True)
        return scored[:keep_n]

    scored = sorted(
        combos,
        key=lambda cb: combo_strength_percentile(cb[0], cb[1]),
    )
    return scored[:keep_n]
