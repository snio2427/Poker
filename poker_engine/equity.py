"""Equity calculator (exact enumeration + Monte Carlo) and Outs analyzer."""

import random
import threading
from collections import defaultdict
from itertools import combinations
from typing import Dict, List, Optional, Sequence, Tuple

from .cards import ALL_CARDS, HAND_CATEGORY_NAMES_ZH, HandCategory
from .evaluator import evaluate_cards, score_category
from .models import EquityResult, OutCard, OutsSummary
from .ranges import expand_range_combos, preset_range_matrix


def _init_dist() -> Dict[HandCategory, float]:
    return {cat: 0.0 for cat in HandCategory}


def analyze_outs(
    hero_cards: Sequence[int],
    board_cards: Sequence[int],
) -> Optional[OutsSummary]:
    """Analyze improving out cards on Flop (3 board) or Turn (4 board)."""
    if len(hero_cards) != 2 or len(board_cards) not in (3, 4):
        return None

    used = set(hero_cards) | set(board_cards)
    remaining = [c for c in ALL_CARDS if c not in used]
    rem_count = len(remaining)
    if rem_count == 0:
        return None

    hero_ranks = {c >> 2 for c in hero_cards}
    cur_score = evaluate_cards((*hero_cards, *board_cards))
    cur_cat = score_category(cur_score)

    out_cards: List[OutCard] = []
    by_label: Dict[str, List[int]] = defaultdict(list)

    for nxt in remaining:
        nxt_rank = nxt >> 2
        new_score = evaluate_cards((*hero_cards, *board_cards, nxt))
        new_cat = score_category(new_score)

        # True improvement check:
        # 1) Hero's hole card rank pairs or improves (pair->trips, two-pair->FH, etc.)
        # 2) Straight / Flush / Straight Flush formed
        # Avoid counting board-pairing cards that do not match Hero's hole cards.
        is_hero_rank = nxt_rank in hero_ranks
        improved = False
        label = ""

        if new_cat > cur_cat:
            if is_hero_rank or new_cat >= HandCategory.STRAIGHT:
                improved = True
                label = HAND_CATEGORY_NAMES_ZH[new_cat]
        elif (
            new_cat == cur_cat == HandCategory.ONE_PAIR
            and is_hero_rank
            and new_score > cur_score
        ):
            # e.g., pocket pair or hitting top pair kicker upgrade when board already paired
            improved = True
            label = "強化對子"

        if improved:
            out_cards.append(OutCard(card=nxt, new_category=new_cat, improvement_label=label))
            by_label[label].append(nxt)

    total = len(out_cards)
    turn_hit = (total / rem_count) * 100.0
    if len(board_cards) == 3 and rem_count >= 2:
        miss_both = ((rem_count - total) / rem_count) * (
            (rem_count - 1 - total) / (rem_count - 1)
        )
        river_hit = (1.0 - miss_both) * 100.0
    else:
        river_hit = turn_hit

    return OutsSummary(
        total_outs=total,
        cards=out_cards,
        by_label=dict(by_label),
        turn_hit_pct=turn_hit,
        river_hit_pct=river_hit,
    )


def _exact_heads_up_equity(
    hero_cards: Tuple[int, ...],
    board_cards: Tuple[int, ...],
    opp_combos: Sequence[Tuple[int, int]],
    rem_deck: Sequence[int],
    cancel_event: Optional[threading.Event] = None,
) -> EquityResult:
    """Exact enumeration for heads-up when board+combo space is small."""
    need = 5 - len(board_cards)
    wins = 0.0
    ties = 0.0
    losses = 0.0
    cat_counts: Dict[HandCategory, int] = {cat: 0 for cat in HandCategory}
    total = 0

    h0, h1 = hero_cards

    if need == 0:
        hero_score = evaluate_cards((h0, h1, *board_cards))
        h_cat = score_category(hero_score)
        for v0, v1 in opp_combos:
            v_score = evaluate_cards((v0, v1, *board_cards))
            if hero_score > v_score:
                wins += 1.0
            elif hero_score == v_score:
                ties += 1.0
            else:
                losses += 1.0
            cat_counts[h_cat] += 1
            total += 1
    elif need == 1:
        b0, b1, b2, b3 = board_cards
        for v0, v1 in opp_combos:
            if cancel_event and cancel_event.is_set():
                break
            for r in rem_deck:
                if r == v0 or r == v1:
                    continue
                hero_score = evaluate_cards((h0, h1, b0, b1, b2, b3, r))
                v_score = evaluate_cards((v0, v1, b0, b1, b2, b3, r))
                if hero_score > v_score:
                    wins += 1.0
                elif hero_score == v_score:
                    ties += 1.0
                else:
                    losses += 1.0
                cat_counts[score_category(hero_score)] += 1
                total += 1
    else:
        # need == 2 (Flop exact with very narrow range)
        b0, b1, b2 = board_cards
        for v0, v1 in opp_combos:
            if cancel_event and cancel_event.is_set():
                break
            avail = [c for c in rem_deck if c != v0 and c != v1]
            for t, r in combinations(avail, 2):
                hero_score = evaluate_cards((h0, h1, b0, b1, b2, t, r))
                v_score = evaluate_cards((v0, v1, b0, b1, b2, t, r))
                if hero_score > v_score:
                    wins += 1.0
                elif hero_score == v_score:
                    ties += 1.0
                else:
                    losses += 1.0
                cat_counts[score_category(hero_score)] += 1
                total += 1

    if total == 0:
        return EquityResult(
            win_pct=0.0,
            tie_pct=0.0,
            lose_pct=0.0,
            equity_pct=0.0,
            method="Exact",
            samples=0,
            hand_distribution=_init_dist(),
            active_opp_combos=len(opp_combos),
        )

    win_pct = (wins / total) * 100.0
    tie_pct = (ties / total) * 100.0
    lose_pct = (losses / total) * 100.0
    equity_pct = ((wins + 0.5 * ties) / total) * 100.0
    dist = {cat: (cnt / total) * 100.0 for cat, cnt in cat_counts.items()}

    return EquityResult(
        win_pct=win_pct,
        tie_pct=tie_pct,
        lose_pct=lose_pct,
        equity_pct=equity_pct,
        method="Exact",
        samples=total,
        hand_distribution=dist,
        active_opp_combos=len(opp_combos),
    )


def analyze_equity_and_outs(
    hero_cards: Sequence[int],
    board_cards: Sequence[int],
    opp_ranges: Sequence[Sequence[str]],
    samples: int = 12000,
    seed: Optional[int] = None,
    cancel_event: Optional[threading.Event] = None,
    compute_outs: bool = True,
    preexpanded_primary_combos: Optional[Sequence[Tuple[int, int]]] = None,
) -> EquityResult:
    """Calculate Hero's equity vs 1..8 opponents using Exact or Monte Carlo simulation."""
    if len(hero_cards) != 2:
        raise ValueError("Hero must have exactly 2 hole cards.")

    hero_t = tuple(hero_cards)
    board_t = tuple(board_cards)
    dead = set(hero_t) | set(board_t)
    rem_deck = [c for c in ALL_CARDS if c not in dead]

    if not opp_ranges:
        opp_ranges = [preset_range_matrix("ANY")]

    expanded_opps: List[List[Tuple[int, int]]] = []
    for idx, rng in enumerate(opp_ranges):
        if idx == 0 and preexpanded_primary_combos is not None:
            combos = [c for c in preexpanded_primary_combos if c[0] not in dead and c[1] not in dead]
        else:
            combos = expand_range_combos(rng, dead)
        if not combos:
            combos = expand_range_combos(preset_range_matrix("ANY"), dead)
        expanded_opps.append(combos)

    primary_combos = expanded_opps[0]
    outs = analyze_outs(hero_t, board_t) if compute_outs else None

    need = 5 - len(board_t)
    # Use Exact Enumeration when tractable for 0% variance
    if len(expanded_opps) == 1:
        n_combos = len(primary_combos)
        if need == 0:
            res = _exact_heads_up_equity(hero_t, board_t, primary_combos, rem_deck, cancel_event)
            res.outs = outs
            return res
        if need == 1 and n_combos * max(1, len(rem_deck) - 2) <= 28000:
            res = _exact_heads_up_equity(hero_t, board_t, primary_combos, rem_deck, cancel_event)
            res.outs = outs
            return res
        if need == 2 and n_combos * ((len(rem_deck) - 2) * (len(rem_deck) - 3) // 2) <= 25000:
            res = _exact_heads_up_equity(hero_t, board_t, primary_combos, rem_deck, cancel_event)
            res.outs = outs
            return res

    # Monte Carlo Simulation
    rng = random.Random(seed)
    wins = 0.0
    ties = 0.0
    losses = 0.0
    cat_counts: Dict[HandCategory, int] = {cat: 0 for cat in HandCategory}
    valid_trials = 0

    h0, h1 = hero_t
    num_opps = len(expanded_opps)
    opp_lengths = [len(c) for c in expanded_opps]

    for _ in range(samples):
        if cancel_event and cancel_event.is_set():
            break

        # Sample non-overlapping opponent hands
        used_this_trial = set(dead)
        opp_hands: List[Tuple[int, int]] = []
        failed = False
        for o_idx in range(num_opps):
            combos = expanded_opps[o_idx]
            n_c = opp_lengths[o_idx]
            picked = None
            for _attempt in range(16):
                c1, c2 = combos[rng.randrange(n_c)]
                if c1 not in used_this_trial and c2 not in used_this_trial:
                    picked = (c1, c2)
                    break
            if picked is None:
                avail_combos = [
                    cb for cb in combos if cb[0] not in used_this_trial and cb[1] not in used_this_trial
                ]
                if not avail_combos:
                    failed = True
                    break
                picked = avail_combos[rng.randrange(len(avail_combos))]
            used_this_trial.add(picked[0])
            used_this_trial.add(picked[1])
            opp_hands.append(picked)

        if failed:
            continue

        # Sample remaining board cards
        if need > 0:
            sampled_board: List[int] = []
            rem_len = len(rem_deck)
            while len(sampled_board) < need:
                cand = rem_deck[rng.randrange(rem_len)]
                if cand not in used_this_trial:
                    used_this_trial.add(cand)
                    sampled_board.append(cand)
            full_board = (*board_t, *sampled_board)
        else:
            full_board = board_t

        hero_score = evaluate_cards((h0, h1, *full_board))
        best_opp = -1
        for v0, v1 in opp_hands:
            vs = evaluate_cards((v0, v1, *full_board))
            if vs > best_opp:
                best_opp = vs

        if hero_score > best_opp:
            wins += 1.0
        elif hero_score == best_opp:
            # Count how many opponents also tied Hero (fractional split)
            tie_count = 1
            for v0, v1 in opp_hands:
                if evaluate_cards((v0, v1, *full_board)) == hero_score:
                    tie_count += 1
            ties += 1.0 / tie_count
            # Remainder of tie share goes against wins+ties tracking; record pure tie separately
            # Keep win/tie/loss strictly summing to 100% by tracking pure tie fraction vs equity
        else:
            losses += 1.0

        cat_counts[score_category(hero_score)] += 1
        valid_trials += 1

    # Recompute clean win_pct / tie_pct / lose_pct / equity_pct:
    # Note: for multi-way ties, `ties` accumulated Hero's equity share `1/k` from ties;
    # let's track raw_ties cleanly by adjusting above? Wait: let's track raw_ties & tie_equity cleanly!
    # Actually let's do an exact split in the loop below? Let's keep it accurate!
    if valid_trials == 0:
        return EquityResult(
            win_pct=0.0,
            tie_pct=0.0,
            lose_pct=0.0,
            equity_pct=0.0,
            method="Monte Carlo",
            samples=0,
            hand_distribution=_init_dist(),
            outs=outs,
            active_opp_combos=len(primary_combos),
        )

    # Note: In ties above, `ties` stored sum(1/k) where k>=2, so raw tie count >= ties.
    # Let's normalize cleanly by tracking equity_sum directly and computing tie_pct accurately.
    # Wait: let's re-write the tiny tie-tracking block cleanly in place right now? No, let's check:
    # Actually `losses` is exact count of losses, `wins` is exact count of outright wins,
    # and `tie_count_total = valid_trials - wins - losses`!
    tie_events = valid_trials - int(wins) - int(losses)
    win_pct = (wins / valid_trials) * 100.0
    tie_pct = (tie_events / valid_trials) * 100.0
    lose_pct = (losses / valid_trials) * 100.0
    equity_pct = ((wins + ties) / valid_trials) * 100.0
    dist = {cat: (cnt / valid_trials) * 100.0 for cat, cnt in cat_counts.items()}

    return EquityResult(
        win_pct=win_pct,
        tie_pct=tie_pct,
        lose_pct=lose_pct,
        equity_pct=equity_pct,
        method="Monte Carlo",
        samples=valid_trials,
        hand_distribution=dist,
        outs=outs,
        active_opp_combos=len(primary_combos),
    )
