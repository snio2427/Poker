"""Cash-game Expected Value (EV) decision engine and action recommender."""

import threading
from typing import List, Optional, Sequence, Tuple

from .equity import analyze_equity_and_outs
from .evaluator import evaluate_cards
from .models import ActionEV, EquityResult, Street, TableState
from .ranges import RANGE_PRESETS, expand_range_combos, filter_continuing_range, preset_range_matrix


def apply_rake(pot_bb: float, rake_pct: float, rake_cap_bb: float, is_postflop: bool) -> float:
    """Apply cash-game rake (no flop, no drop)."""
    if not is_postflop or rake_pct <= 0.0 or pot_bb <= 0.0:
        return pot_bb
    rake = min(pot_bb * (rake_pct / 100.0), max(0.0, rake_cap_bb))
    return max(0.0, pot_bb - rake)


def estimate_fold_equity(
    state: TableState,
    added_pressure_bb: float,
    fold_override_pct: Optional[float] = None,
) -> float:
    """Estimate probability (0..1) that all remaining opponents fold to Hero's bet/raise."""
    if fold_override_pct is not None:
        return max(0.0, min(0.95, fold_override_pct / 100.0))

    opps = state.active_opponents
    if not opps:
        return 0.0

    primary = opps[0]
    preset = RANGE_PRESETS.get(primary.archetype, RANGE_PRESETS["TAG"])
    base_fold = preset.default_fold_to_bet / 100.0

    pot = max(state.pot_bb, 1.0)
    bet_ratio = max(0.1, added_pressure_bb / pot)
    # Scaling around standard 66% pot sizing: larger bets & overbets generate higher fold equity
    if bet_ratio <= 1.2:
        size_factor = min(1.30, max(0.62, 0.72 + 0.42 * (bet_ratio ** 0.7)))
    else:
        size_factor = min(1.75, 1.20 + 0.22 * min(bet_ratio - 1.2, 2.5))
    max_fold = 0.74 if (state.street != Street.PREFLOP and state.to_call_bb > 0) else 0.85
    single_fold = max(0.08, min(max_fold, base_fold * size_factor))

    if state.street == Street.PREFLOP:
        # Preflop raises into unopened/single-raise pots see slightly higher fold rates vs wide ranges
        single_fold = min(0.85, single_fold * 1.08)

    # Multi-way discount: everyone must fold for Hero to take the pot uncontested
    n_opps = max(1, len(opps))
    total_fold = single_fold ** n_opps
    return max(0.03, min(0.90, total_fold))


def _implied_odds_adjustment(
    state: TableState,
    equity: EquityResult,
    call_amount_bb: float,
    spr: float,
) -> float:
    """Estimate EV adjustment (BB) from position realization and drawing implied odds."""
    if not state.include_implied_odds or state.street == Street.RIVER:
        return 0.0

    eq = equity.equity_pct / 100.0
    rem_stack = max(0.0, state.effective_stack_bb - call_amount_bb)
    adj = 0.0

    # Drawing hands with good SPR gain implied odds when hitting hidden/nut outs
    if equity.outs and equity.outs.total_outs >= 4 and eq < 0.58 and spr >= 1.5:
        hit_prob = equity.outs.turn_hit_pct / 100.0
        potential_extra = min(rem_stack * 0.22, state.pot_bb * 0.40)
        adj += hit_prob * potential_extra * (1.05 if state.is_hero_ip else 0.85)

    # Positional equity realization adjustment
    if state.is_hero_ip:
        adj += state.pot_bb * 0.025 * eq
    else:
        adj -= state.pot_bb * 0.04 * (1.0 - abs(2 * eq - 1.0))

    return adj


def _hero_continuing_equity(
    state: TableState,
    primary_opp_combos: Sequence[Tuple[int, int]],
    opp_ranges: Sequence[Sequence[str]],
    fold_prob: float,
    base_equity_pct: float,
    cancel_event: Optional[threading.Event] = None,
) -> float:
    """Estimate Hero's equity if Villain calls a bet/raise (tightened continuing range)."""
    if not primary_opp_combos or fold_prob <= 0.05:
        return base_equity_pct

    cont_frac = max(0.06, 1.0 - fold_prob)
    cont_combos = filter_continuing_range(
        primary_opp_combos,
        state.board_cards,
        cont_frac,
        evaluate_cards,
    )
    if not cont_combos:
        return base_equity_pct

    res = analyze_equity_and_outs(
        hero_cards=state.hero_cards,
        board_cards=state.board_cards,
        opp_ranges=opp_ranges,
        samples=3500,
        seed=42,
        cancel_event=cancel_event,
        compute_outs=False,
        preexpanded_primary_combos=cont_combos,
    )
    return res.equity_pct


def recommend_actions(
    state: TableState,
    equity: EquityResult,
    opp_ranges: Sequence[Sequence[str]],
    primary_opp_combos: Optional[Sequence[Tuple[int, int]]] = None,
    fold_equity_override: Optional[float] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[List[ActionEV], float, float, float, str]:
    """Evaluate all legal Hero actions and return sorted ActionEVs + table metrics."""
    pot = max(0.01, state.pot_bb)
    to_call = max(0.0, state.to_call_bb)
    eff_stack = max(0.0, state.effective_stack_bb)
    eq = equity.equity_pct / 100.0
    is_postflop = state.street != Street.PREFLOP

    dead = set(state.hero_cards) | set(state.board_cards)
    if primary_opp_combos is None:
        base_rng = opp_ranges[0] if opp_ranges else preset_range_matrix("TAG")
        primary_opp_combos = expand_range_combos(base_rng, dead)

    # Core cash-game metrics
    actual_call = min(to_call, eff_stack)
    pot_odds_pct = (actual_call / (pot + actual_call)) * 100.0 if actual_call > 0 else 0.0
    spr = eff_stack / pot if pot > 0 else 0.0
    mdf_pct = (pot / (pot + actual_call)) * 100.0 if actual_call > 0 else 100.0

    actions: List[ActionEV] = []

    # 1. Fold (when facing a bet) or Check (when to_call == 0)
    if actual_call > 0:
        actions.append(
            ActionEV(
                action_key="FOLD",
                label="棄牌 (Fold)",
                bet_size_bb=0.0,
                ev_bb=0.0,
                ev_raw_bb=0.0,
                win_vs_continue_pct=0.0,
                fold_equity_pct=0.0,
                break_even_fold_pct=None,
                note="放棄目前底池，止損 EV = 0.00 BB。",
            )
        )

        final_pot_call = pot + actual_call
        net_pot_call = apply_rake(final_pot_call, state.rake_pct, state.rake_cap_bb, is_postflop)
        ev_call_raw = eq * net_pot_call - actual_call
        imp_adj = _implied_odds_adjustment(state, equity, actual_call, spr)
        ev_call = ev_call_raw + imp_adj
        call_label = "跟注 All-In (Call)" if actual_call >= eff_stack - 1e-6 else f"跟注 (Call {actual_call:.1f} BB)"
        actions.append(
            ActionEV(
                action_key="CALL",
                label=call_label,
                bet_size_bb=actual_call,
                ev_bb=ev_call,
                ev_raw_bb=ev_call_raw,
                win_vs_continue_pct=equity.equity_pct,
                fold_equity_pct=0.0,
                break_even_fold_pct=None,
                note=(
                    f"需勝率 {pot_odds_pct:.1f}%，目前真實勝率 {equity.equity_pct:.1f}%"
                    + (f"（含隱含/位置調整 {imp_adj:+.2f} BB）" if abs(imp_adj) >= 0.05 else "")
                ),
            )
        )
    else:
        net_pot_check = apply_rake(pot, state.rake_pct, state.rake_cap_bb, is_postflop)
        eqr = 1.0 if state.street == Street.RIVER else (1.03 if state.is_hero_ip else 0.92)
        if not state.include_implied_odds:
            eqr = 1.0
        ev_check_raw = eq * net_pot_check
        ev_check = min(net_pot_check, ev_check_raw * eqr)
        actions.append(
            ActionEV(
                action_key="CHECK",
                label="過牌 (Check)",
                bet_size_bb=0.0,
                ev_bb=ev_check,
                ev_raw_bb=ev_check_raw,
                win_vs_continue_pct=equity.equity_pct,
                fold_equity_pct=0.0,
                break_even_fold_pct=None,
                note=f"免費看下一張牌／攤牌（位置實現率 {eqr:.0%}）。",
            )
        )

    # 2. Aggressive Bet / Raise candidates
    if eff_stack > actual_call + 1e-4:
        candidates: List[Tuple[str, str, float]] = []
        if actual_call == 0:
            # Bet sizing buckets
            for key, label, mult in (
                ("BET_33", "下注 33% 底池", 0.33),
                ("BET_50", "下注 50% 底池", 0.50),
                ("BET_75", "下注 75% 底池", 0.75),
                ("BET_100", "下注 100% 底池", 1.00),
            ):
                sz = round(pot * mult, 2)
                if 0.5 <= sz < eff_stack - 0.1:
                    candidates.append((key, f"{label} ({sz:.1f} BB)", sz))
            candidates.append(("ALL_IN", f"全下 All-In ({eff_stack:.1f} BB)", eff_stack))
        else:
            # Raise sizing buckets when facing a bet
            min_raise = min(eff_stack, round(actual_call * 2.5, 2))
            pot_raise = min(eff_stack, round(pot + 2.0 * actual_call, 2))
            if min_raise < eff_stack - 0.1:
                candidates.append(("RAISE_25X", f"加注 2.5x ({min_raise:.1f} BB)", min_raise))
            if pot_raise > min_raise + 0.5 and pot_raise < eff_stack - 0.1:
                candidates.append(("RAISE_POT", f"滿池加注 ({pot_raise:.1f} BB)", pot_raise))
            candidates.append(("ALL_IN", f"加注全下 All-In ({eff_stack:.1f} BB)", eff_stack))

        # Deduplicate nearly identical sizes
        seen_sizes: List[float] = []
        for key, label, bet_sz in candidates:
            if any(abs(bet_sz - s) < 0.25 for s in seen_sizes):
                continue
            seen_sizes.append(bet_sz)

            added_pressure = max(0.1, bet_sz - actual_call)
            fold_prob = estimate_fold_equity(state, added_pressure, fold_equity_override)
            eq_vs_cont_pct = _hero_continuing_equity(
                state, primary_opp_combos, opp_ranges, fold_prob, equity.equity_pct, cancel_event
            )
            eq_vs_cont = eq_vs_cont_pct / 100.0

            # If opponent folds, Hero wins current pot (no rake preflop; raked postflop if flop seen)
            pot_if_fold = apply_rake(pot, state.rake_pct, state.rake_cap_bb, is_postflop)
            # If opponent calls, opponent adds (bet_sz - actual_call) to match Hero's raise/bet
            opp_add = max(0.0, bet_sz - actual_call)
            final_pot_if_called = pot + bet_sz + opp_add
            net_pot_if_called = apply_rake(
                final_pot_if_called, state.rake_pct, state.rake_cap_bb, True
            )

            ev_when_called = eq_vs_cont * net_pot_if_called - bet_sz
            ev_bet_raw = fold_prob * pot_if_fold + (1.0 - fold_prob) * ev_when_called
            # Slight aggression bonus IP on non-river streets
            agg_adj = 0.0
            if state.include_implied_odds and state.street != Street.RIVER and bet_sz < eff_stack:
                agg_adj = state.pot_bb * (0.015 if state.is_hero_ip else -0.01)

            ev_bet = ev_bet_raw + agg_adj
            be_fold = (bet_sz / (pot_if_fold + bet_sz)) * 100.0 if (pot_if_fold + bet_sz) > 0 else 0.0

            actions.append(
                ActionEV(
                    action_key=key,
                    label=label,
                    bet_size_bb=bet_sz,
                    ev_bb=ev_bet,
                    ev_raw_bb=ev_bet_raw,
                    win_vs_continue_pct=eq_vs_cont_pct,
                    fold_equity_pct=fold_prob * 100.0,
                    break_even_fold_pct=be_fold,
                    note=(
                        f"預估棄牌率 {fold_prob*100:.0f}%｜被跟注後勝率 {eq_vs_cont_pct:.1f}%｜"
                        f"純詐唬損益兩平棄牌率 {be_fold:.0f}%"
                    ),
                )
            )

    # Sort descending by EV (tie-break: lower variance / smaller bet)
    actions.sort(key=lambda a: (round(a.ev_bb, 4), -a.bet_size_bb), reverse=True)
    if actions:
        actions[0].is_best = True

    best = actions[0]
    summary_zh = _build_summary_zh(state, equity, best, pot_odds_pct, spr)
    return actions, pot_odds_pct, spr, mdf_pct, summary_zh


def _build_summary_zh(
    state: TableState,
    equity: EquityResult,
    best: ActionEV,
    pot_odds_pct: float,
    spr: float,
) -> str:
    """Create a concise Traditional Chinese tactical recommendation summary."""
    pos_text = "有利位置 (IP)" if state.is_hero_ip else "不利位置 (OOP)"
    parts = [
        f"當前位於{state.street.label_zh}，{pos_text}，SPR = {spr:.2f}。",
        f"Hero 對抗設定範圍勝率為 {equity.equity_pct:.1f}%",
    ]
    if state.to_call_bb > 0:
        edge = equity.equity_pct - pot_odds_pct
        relation = "高於" if edge >= 0 else "低於"
        parts.append(
            f"跟注底池賠率門檻為 {pot_odds_pct:.1f}%（勝率{relation}門檻 {abs(edge):.1f}%）。"
        )
    else:
        parts.append("目前無人下注，可自由選擇過牌控池或主動下注獲取價值／棄牌率。")

    if equity.outs and equity.outs.total_outs > 0:
        parts.append(
            f"聽牌補牌共 {equity.outs.total_outs} 張 Outs（下一張命中率 {equity.outs.turn_hit_pct:.1f}%）。"
        )

    parts.append(f"綜合期望值最高打法為【{best.label}】，預期 EV = {best.ev_bb:+.2f} BB。")
    return " ".join(parts)
