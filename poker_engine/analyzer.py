"""High-level table state analyzer orchestrating equity, EV, and trees."""

import threading
from typing import List, Optional, Sequence

from .equity import analyze_equity_and_outs
from .ev_engine import recommend_actions
from .models import AnalysisReport, TableState
from .prob_tree import build_probability_tree
from .ranges import expand_range_combos, preset_range_matrix


def resolve_opponent_ranges(state: TableState) -> List[Sequence[str]]:
    """Collect active opponent hand ranges from TableState seats."""
    opps = state.active_opponents
    if not opps:
        return [preset_range_matrix("TAG")]
    ranges: List[Sequence[str]] = []
    for seat in opps:
        if seat.custom_range is not None and len(seat.custom_range) > 0:
            ranges.append(seat.custom_range)
        else:
            ranges.append(preset_range_matrix(seat.archetype))
    return ranges


def analyze_table(
    state: TableState,
    samples: int = 12000,
    seed: Optional[int] = None,
    cancel_event: Optional[threading.Event] = None,
) -> AnalysisReport:
    """Run complete equity, outs, EV recommendation, and Win % tree analysis."""
    if len(state.hero_cards) != 2:
        raise ValueError("請先選擇 2 張 Hero 底牌。")

    expected_board = state.street.board_size
    if len(state.board_cards) != expected_board:
        raise ValueError(
            f"{state.street.label_zh}需要 {expected_board} 張公牌（目前 {len(state.board_cards)} 張）。"
        )

    dead = set(state.hero_cards) | set(state.board_cards)
    opp_ranges = resolve_opponent_ranges(state)
    primary_combos = expand_range_combos(opp_ranges[0], dead)
    if not primary_combos:
        primary_combos = expand_range_combos(preset_range_matrix("ANY"), dead)

    equity = analyze_equity_and_outs(
        hero_cards=state.hero_cards,
        board_cards=state.board_cards,
        opp_ranges=opp_ranges,
        samples=samples,
        seed=seed,
        cancel_event=cancel_event,
        compute_outs=True,
        preexpanded_primary_combos=primary_combos,
    )

    actions, pot_odds_pct, spr, mdf_pct, summary_zh = recommend_actions(
        state=state,
        equity=equity,
        opp_ranges=opp_ranges,
        primary_opp_combos=primary_combos,
        fold_equity_override=state.villain_fold_to_cbet_pct,
        cancel_event=cancel_event,
    )

    decision_tree, outcome_tree = build_probability_tree(
        state=state,
        equity=equity,
        actions=actions,
        opp_ranges=opp_ranges,
        primary_opp_combos=primary_combos,
        cancel_event=cancel_event,
    )

    return AnalysisReport(
        equity=equity,
        actions=actions,
        best_action=actions[0],
        pot_odds_pct=pot_odds_pct,
        spr=spr,
        mdf_pct=mdf_pct,
        summary_zh=summary_zh,
        decision_tree=decision_tree,
        outcome_tree=outcome_tree,
    )
