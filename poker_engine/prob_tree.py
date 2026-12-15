"""Subsequent Win % Probability Tree & Decision Tree builder."""

import random
import threading
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

from .cards import ALL_CARDS, HAND_CATEGORY_NAMES_ZH, HandCategory, card_to_pretty
from .equity import analyze_equity_and_outs
from .evaluator import evaluate_cards, score_category
from .models import ActionEV, EquityResult, Street, TableState, TreeNode
from .ranges import expand_range_combos, preset_range_matrix


def build_decision_tree(
    state: TableState,
    equity: EquityResult,
    actions: Sequence[ActionEV],
    outcome_tree: TreeNode,
) -> TreeNode:
    """Build Hero Decision -> Villain Response -> Subsequent Runout Tree."""
    root = TreeNode(
        node_id="dec_root",
        title=f"{state.street.value} 決策節點",
        subtitle=f"底池 {state.pot_bb:.1f} BB｜Hero 勝率 {equity.equity_pct:.1f}%",
        branch_prob_pct=100.0,
        win_pct=equity.equity_pct,
        ev_bb=actions[0].ev_bb if actions else 0.0,
        node_type="root",
    )

    # Select representative actions (Fold, Check/Call, Best Bet/Raise, and up to 1 alternative bet)
    selected: List[ActionEV] = []
    seen_keys = set()
    for key in ("FOLD", "CHECK", "CALL"):
        for a in actions:
            if a.action_key == key and key not in seen_keys:
                selected.append(a)
                seen_keys.add(key)

    bet_actions = [a for a in actions if a.action_key not in ("FOLD", "CHECK", "CALL")]
    for a in bet_actions[:2]:
        selected.append(a)
    selected.sort(key=lambda a: a.ev_bb, reverse=True)

    for idx, act in enumerate(selected):
        act_node = TreeNode(
            node_id=f"act_{idx}_{act.action_key}",
            title=act.label + (" ★最佳" if act.is_best else ""),
            subtitle=f"EV: {act.ev_bb:+.2f} BB",
            branch_prob_pct=100.0 / len(selected),
            win_pct=act.win_vs_continue_pct,
            ev_bb=act.ev_bb,
            node_type="action",
        )

        if act.action_key == "FOLD":
            act_node.children.append(
                TreeNode(
                    node_id=f"act_{idx}_fold_end",
                    title="直接棄牌結束",
                    subtitle="止損不投入新籌碼",
                    branch_prob_pct=100.0,
                    win_pct=0.0,
                    ev_bb=0.0,
                    node_type="showdown",
                )
            )
        elif act.action_key in ("CHECK", "CALL"):
            # Attach subsequent street outcomes directly under Check/Call
            for c_idx, bucket in enumerate(outcome_tree.children):
                cloned = _clone_subtree(bucket, f"act_{idx}_out_{c_idx}")
                act_node.children.append(cloned)
        else:
            # Bet / Raise splits into Villain Fold vs Villain Call
            f_pct = act.fold_equity_pct
            c_pct = max(0.0, 100.0 - f_pct)
            act_node.children.append(
                TreeNode(
                    node_id=f"act_{idx}_vfold",
                    title="對手棄牌 (Fold)",
                    subtitle=f"立即贏得底池 {state.pot_bb:.1f} BB",
                    branch_prob_pct=f_pct,
                    win_pct=100.0,
                    ev_bb=state.pot_bb,
                    node_type="response",
                )
            )
            call_resp = TreeNode(
                node_id=f"act_{idx}_vcall",
                title="對手跟注 (Call)",
                subtitle=f"對抗續戰範圍勝率 {act.win_vs_continue_pct:.1f}%",
                branch_prob_pct=c_pct,
                win_pct=act.win_vs_continue_pct,
                ev_bb=None,
                node_type="response",
            )
            for c_idx, bucket in enumerate(outcome_tree.children):
                call_resp.children.append(
                    _clone_subtree(bucket, f"act_{idx}_vcall_out_{c_idx}")
                )
            act_node.children.append(call_resp)

        root.children.append(act_node)

    return root


def _clone_subtree(node: TreeNode, prefix: str) -> TreeNode:
    """Deep clone a TreeNode subtree with unique IDs."""
    return TreeNode(
        node_id=prefix,
        title=node.title,
        subtitle=node.subtitle,
        branch_prob_pct=node.branch_prob_pct,
        win_pct=node.win_pct,
        ev_bb=node.ev_bb,
        node_type=node.node_type,
        sample_cards=list(node.sample_cards),
        children=[_clone_subtree(ch, f"{prefix}_{i}") for i, ch in enumerate(node.children)],
    )


def build_outcome_tree(
    state: TableState,
    equity: EquityResult,
    opp_ranges: Sequence[Sequence[str]],
    primary_opp_combos: Sequence[Tuple[int, int]],
    cancel_event: Optional[threading.Event] = None,
) -> TreeNode:
    """Build street-by-street subsequent Win % probability tree.

    Guarantees that direct child branch_prob_pct values sum to 100.0%.
    """
    hero_t = tuple(state.hero_cards)
    board_t = tuple(state.board_cards)
    dead = set(hero_t) | set(board_t)
    rem_deck = [c for c in ALL_CARDS if c not in dead]

    if not primary_opp_combos:
        primary_opp_combos = expand_range_combos(preset_range_matrix("ANY"), dead)

    if state.street == Street.RIVER or len(board_t) == 5:
        return _build_river_showdown_tree(hero_t, board_t, equity, primary_opp_combos)

    if state.street == Street.TURN or len(board_t) == 4:
        return _build_turn_to_river_tree(
            hero_t, board_t, equity, primary_opp_combos, rem_deck, cancel_event
        )

    if state.street == Street.FLOP or len(board_t) == 3:
        return _build_flop_to_turn_tree(
            hero_t, board_t, equity, primary_opp_combos, rem_deck, cancel_event
        )

    # Preflop -> Flop texture branches
    return _build_preflop_to_flop_tree(
        hero_t, equity, opp_ranges, primary_opp_combos, rem_deck, cancel_event
    )


def _build_river_showdown_tree(
    hero_cards: Tuple[int, ...],
    board_cards: Tuple[int, ...],
    equity: EquityResult,
    opp_combos: Sequence[Tuple[int, int]],
) -> TreeNode:
    """Exact showdown breakdown across Villain's combo range on River."""
    root = TreeNode(
        node_id="out_river_root",
        title="河牌攤牌勝率分支 (River Showdown)",
        subtitle=f"對抗 {len(opp_combos)} 個對手組合｜總勝率 {equity.equity_pct:.1f}%",
        branch_prob_pct=100.0,
        win_pct=equity.equity_pct,
        node_type="root",
    )

    h_score = evaluate_cards((*hero_cards, *board_cards))
    win_cnt = tie_cnt = lose_cnt = 0
    for v0, v1 in opp_combos:
        vs = evaluate_cards((v0, v1, *board_cards))
        if h_score > vs:
            win_cnt += 1
        elif h_score == vs:
            tie_cnt += 1
        else:
            lose_cnt += 1

    total = max(1, win_cnt + tie_cnt + lose_cnt)
    buckets = [
        ("r_win", "領先組合 (Hero 勝)", win_cnt, 100.0),
        ("r_tie", "平手組合 (Chop)", tie_cnt, 50.0),
        ("r_lose", "落後組合 (Hero 敗)", lose_cnt, 0.0),
    ]
    for nid, title, cnt, w_pct in buckets:
        if cnt == 0:
            continue
        root.children.append(
            TreeNode(
                node_id=nid,
                title=title,
                subtitle=f"{cnt} / {total} 組對手牌",
                branch_prob_pct=(cnt / total) * 100.0,
                win_pct=w_pct,
                node_type="showdown",
            )
        )
    return root


def _build_turn_to_river_tree(
    hero_cards: Tuple[int, ...],
    board_cards: Tuple[int, ...],
    equity: EquityResult,
    opp_combos: Sequence[Tuple[int, int]],
    rem_deck: Sequence[int],
    cancel_event: Optional[threading.Event] = None,
) -> TreeNode:
    """Evaluate every possible River card (exact across sampled/full villain combos)."""
    root = TreeNode(
        node_id="out_turn_root",
        title="Turn → River 後續勝率樹",
        subtitle=f"窮舉剩餘 {len(rem_deck)} 張河牌｜當前勝率 {equity.equity_pct:.1f}%",
        branch_prob_pct=100.0,
        win_pct=equity.equity_pct,
        node_type="root",
    )

    # Cap combos at 180 stratified sample if huge so 46 river cards run < 150ms
    combos = _stratify_combos(opp_combos, max_combos=180)
    h0, h1 = hero_cards
    b0, b1, b2, b3 = board_cards

    buckets: Dict[str, List[Tuple[int, float, HandCategory]]] = {
        "crush": [],   # win >= 80%
        "ahead": [],   # 50 <= win < 80
        "close": [],   # 20 <= win < 50
        "behind": [],  # win < 20
    }

    for r_card in rem_deck:
        if cancel_event and cancel_event.is_set():
            break
        h_score = evaluate_cards((h0, h1, b0, b1, b2, b3, r_card))
        h_cat = score_category(h_score)
        wins = ties = total = 0.0
        for v0, v1 in combos:
            if v0 == r_card or v1 == r_card:
                continue
            v_score = evaluate_cards((v0, v1, b0, b1, b2, b3, r_card))
            if h_score > v_score:
                wins += 1.0
            elif h_score == v_score:
                ties += 1.0
            total += 1.0
        w_pct = ((wins + 0.5 * ties) / total) * 100.0 if total > 0 else 50.0
        if w_pct >= 80.0:
            buckets["crush"].append((r_card, w_pct, h_cat))
        elif w_pct >= 50.0:
            buckets["ahead"].append((r_card, w_pct, h_cat))
        elif w_pct >= 20.0:
            buckets["close"].append((r_card, w_pct, h_cat))
        else:
            buckets["behind"].append((r_card, w_pct, h_cat))

    total_cards = max(1, sum(len(v) for v in buckets.values()))
    meta = [
        ("crush", "強勢必勝 / 大幅領先河牌 (勝率 ≥80%)"),
        ("ahead", "優勢領先河牌 (勝率 50%～80%)"),
        ("close", "邊緣 / 抓詐唬河牌 (勝率 20%～50%)"),
        ("behind", "危險 / 落後河牌 (勝率 <20%)"),
    ]
    for b_key, b_title in meta:
        items = buckets[b_key]
        if not items:
            continue
        avg_w = sum(x[1] for x in items) / len(items)
        items_sorted = sorted(items, key=lambda x: x[1], reverse=True)
        sample_cards = [x[0] for x in items_sorted[:6]]
        card_txt = " ".join(card_to_pretty(c) for c in sample_cards)
        node = TreeNode(
            node_id=f"turn_{b_key}",
            title=b_title,
            subtitle=f"{len(items)} 張牌 ({card_txt}{'...' if len(items) > 6 else ''})",
            branch_prob_pct=(len(items) / total_cards) * 100.0,
            win_pct=avg_w,
            node_type="card_bucket",
            sample_cards=sample_cards,
        )
        # Top representative individual river cards as children
        for r_card, r_w, r_cat in items_sorted[:4]:
            node.children.append(
                TreeNode(
                    node_id=f"turn_{b_key}_{r_card}",
                    title=f"河牌 {card_to_pretty(r_card)} ({HAND_CATEGORY_NAMES_ZH[r_cat]})",
                    subtitle=f"單張機率 {(1.0 / total_cards)*100:.1f}%",
                    branch_prob_pct=(1.0 / len(items)) * 100.0,
                    win_pct=r_w,
                    node_type="showdown",
                    sample_cards=[r_card],
                )
            )
        root.children.append(node)

    return root


def _build_flop_to_turn_tree(
    hero_cards: Tuple[int, ...],
    board_cards: Tuple[int, ...],
    equity: EquityResult,
    opp_combos: Sequence[Tuple[int, int]],
    rem_deck: Sequence[int],
    cancel_event: Optional[threading.Event] = None,
) -> TreeNode:
    """Enumerate all remaining Turn cards and compute Turn -> River conditional Win %."""
    root = TreeNode(
        node_id="out_flop_root",
        title="Flop → Turn → River 勝率分支樹",
        subtitle=f"掃描 {len(rem_deck)} 張轉牌後續勝率｜當前勝率 {equity.equity_pct:.1f}%",
        branch_prob_pct=100.0,
        win_pct=equity.equity_pct,
        node_type="root",
    )

    combos = _stratify_combos(opp_combos, max_combos=90)
    h0, h1 = hero_cards
    b0, b1, b2 = board_cards
    cur_cat = score_category(evaluate_cards((*hero_cards, *board_cards)))
    hero_ranks = {h0 >> 2, h1 >> 2}
    rng = random.Random(7)

    buckets: Dict[str, List[Tuple[int, float, HandCategory]]] = {
        "upgrade": [],
        "good_turn": [],
        "neutral": [],
        "scare": [],
    }

    for t_card in rem_deck:
        if cancel_event and cancel_event.is_set():
            break

        new_cat = score_category(evaluate_cards((h0, h1, b0, b1, b2, t_card)))
        # Compute Turn -> River conditional equity over sampled/all river cards
        rivers = [c for c in rem_deck if c != t_card]
        if len(combos) * len(rivers) > 1200:
            # Fast stratified river sample (15 river cards across 90 combos = 1350 evals/turn)
            sampled_rivers = rng.sample(rivers, min(15, len(rivers)))
        else:
            sampled_rivers = rivers

        wins = ties = total = 0.0
        for r_card in sampled_rivers:
            h_score = evaluate_cards((h0, h1, b0, b1, b2, t_card, r_card))
            for v0, v1 in combos:
                if v0 == t_card or v1 == t_card or v0 == r_card or v1 == r_card:
                    continue
                v_score = evaluate_cards((v0, v1, b0, b1, b2, t_card, r_card))
                if h_score > v_score:
                    wins += 1.0
                elif h_score == v_score:
                    ties += 1.0
                total += 1.0

        turn_eq = ((wins + 0.5 * ties) / total) * 100.0 if total > 0 else equity.equity_pct

        is_hero_upgrade = (
            new_cat > cur_cat
            and ((t_card >> 2) in hero_ranks or new_cat >= HandCategory.STRAIGHT)
        )
        if is_hero_upgrade and turn_eq >= 55.0:
            buckets["upgrade"].append((t_card, turn_eq, new_cat))
        elif turn_eq >= max(55.0, equity.equity_pct + 5.0):
            buckets["good_turn"].append((t_card, turn_eq, new_cat))
        elif turn_eq >= max(28.0, equity.equity_pct - 10.0):
            buckets["neutral"].append((t_card, turn_eq, new_cat))
        else:
            buckets["scare"].append((t_card, turn_eq, new_cat))

    total_cards = max(1, sum(len(v) for v in buckets.values()))
    meta = [
        ("upgrade", "強力命中補牌 (成強牌 / 聽牌實現)"),
        ("good_turn", "有利轉牌 (維持或擴大領先)"),
        ("neutral", "安全過渡張 / 聽牌延續"),
        ("scare", "威脅張 / 空白張 (勝率下滑)"),
    ]
    for b_key, b_title in meta:
        items = buckets[b_key]
        if not items:
            continue
        avg_w = sum(x[1] for x in items) / len(items)
        items_sorted = sorted(items, key=lambda x: x[1], reverse=True)
        sample_cards = [x[0] for x in items_sorted[:6]]
        card_txt = " ".join(card_to_pretty(c) for c in sample_cards)
        node = TreeNode(
            node_id=f"flop_{b_key}",
            title=b_title,
            subtitle=f"{len(items)} 張 ({card_txt}{'...' if len(items) > 6 else ''})",
            branch_prob_pct=(len(items) / total_cards) * 100.0,
            win_pct=avg_w,
            node_type="card_bucket",
            sample_cards=sample_cards,
        )
        for t_card, t_w, t_cat in items_sorted[:4]:
            node.children.append(
                TreeNode(
                    node_id=f"flop_{b_key}_{t_card}",
                    title=f"轉牌 {card_to_pretty(t_card)} ({HAND_CATEGORY_NAMES_ZH[t_cat]})",
                    subtitle=f"轉牌機率 {(1.0 / total_cards)*100:.1f}% → River 勝率 {t_w:.1f}%",
                    branch_prob_pct=(1.0 / len(items)) * 100.0,
                    win_pct=t_w,
                    node_type="showdown",
                    sample_cards=[t_card],
                )
            )
        root.children.append(node)

    return root


def _build_preflop_to_flop_tree(
    hero_cards: Tuple[int, ...],
    equity: EquityResult,
    opp_ranges: Sequence[Sequence[str]],
    opp_combos: Sequence[Tuple[int, int]],
    rem_deck: Sequence[int],
    cancel_event: Optional[threading.Event] = None,
) -> TreeNode:
    """Simulate Flop texture hits and conditional Flop-to-River Win % from Preflop."""
    root = TreeNode(
        node_id="out_pre_root",
        title="Preflop → Flop 落地結構勝率樹",
        subtitle=f"模擬翻牌命中型態｜總翻前勝率 {equity.equity_pct:.1f}%",
        branch_prob_pct=100.0,
        win_pct=equity.equity_pct,
        node_type="root",
    )

    combos = _stratify_combos(opp_combos, max_combos=100)
    rng = random.Random(17)
    h0, h1 = hero_cards
    hr0, hr1 = h0 >> 2, h1 >> 2
    hs0, hs1 = h0 & 3, h1 & 3

    bucket_wins: Dict[str, List[float]] = defaultdict(list)
    bucket_samples: Dict[str, List[int]] = {}
    trials = 400

    for _ in range(trials):
        if cancel_event and cancel_event.is_set():
            break
        board3 = rng.sample(rem_deck, 3)
        board_ranks = [c >> 2 for c in board3]
        board_suits = [c & 3 for c in board3]
        cat = score_category(evaluate_cards((h0, h1, *board3)))

        # Classify Hero's flop hit
        max_b_rank = max(board_ranks)
        has_fd = (
            (hs0 == hs1 and board_suits.count(hs0) >= 2)
            or board_suits.count(hs0) >= 3
            or board_suits.count(hs1) >= 3
        )
        if cat >= HandCategory.TWO_PAIR and (
            hr0 in board_ranks or hr1 in board_ranks or cat >= HandCategory.STRAIGHT
        ):
            b_key = "monster"
        elif cat == HandCategory.ONE_PAIR and (
            (hr0 == hr1 and hr0 > max_b_rank)
            or (hr0 == max_b_rank)
            or (hr1 == max_b_rank)
        ):
            b_key = "top_pair"
        elif has_fd:
            b_key = "draw"
        elif cat == HandCategory.ONE_PAIR:
            b_key = "mid_pair"
        else:
            b_key = "miss"

        # Quick turn+river rollout on this flop
        rem_after = [c for c in rem_deck if c not in board3]
        wins = ties = tot = 0.0
        for _r in range(12):
            v0, v1 = combos[rng.randrange(len(combos))]
            if v0 in board3 or v1 in board3:
                continue
            avail = [c for c in rem_after if c != v0 and c != v1]
            t, r = rng.sample(avail, 2)
            hs = evaluate_cards((h0, h1, *board3, t, r))
            vs = evaluate_cards((v0, v1, *board3, t, r))
            if hs > vs:
                wins += 1.0
            elif hs == vs:
                ties += 1.0
            tot += 1.0

        eq_val = ((wins + 0.5 * ties) / tot) * 100.0 if tot > 0 else equity.equity_pct
        bucket_wins[b_key].append(eq_val)
        if b_key not in bucket_samples:
            bucket_samples[b_key] = board3

    total_n = max(1, sum(len(v) for v in bucket_wins.values()))
    meta = [
        ("monster", "強成牌 (兩對 / 暗三條 / 順 / 同花)"),
        ("top_pair", "超對 / 擊中頂對"),
        ("draw", "同花聽牌 (Flush Draw)"),
        ("mid_pair", "中低對子 / 口袋對低於公牌"),
        ("miss", "高張未中 (Air / Overcards)"),
    ]
    for b_key, b_title in meta:
        vals = bucket_wins.get(b_key, [])
        if not vals:
            continue
        avg_w = sum(vals) / len(vals)
        sample_b = bucket_samples.get(b_key, [])
        sample_str = " ".join(card_to_pretty(c) for c in sample_b)
        root.children.append(
            TreeNode(
                node_id=f"pre_{b_key}",
                title=b_title,
                subtitle=f"範例牌面 [{sample_str}]｜出現 {len(vals)}/{total_n} 次",
                branch_prob_pct=(len(vals) / total_n) * 100.0,
                win_pct=avg_w,
                node_type="card_bucket",
                sample_cards=sample_b,
            )
        )
    return root


def build_probability_tree(
    state: TableState,
    equity: EquityResult,
    actions: Sequence[ActionEV],
    opp_ranges: Sequence[Sequence[str]],
    primary_opp_combos: Sequence[Tuple[int, int]],
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[TreeNode, TreeNode]:
    """Build both (decision_tree, outcome_tree) for the given table state."""
    outcome_tree = build_outcome_tree(
        state=state,
        equity=equity,
        opp_ranges=opp_ranges,
        primary_opp_combos=primary_opp_combos,
        cancel_event=cancel_event,
    )
    decision_tree = build_decision_tree(
        state=state,
        equity=equity,
        actions=actions,
        outcome_tree=outcome_tree,
    )
    return decision_tree, outcome_tree


def _stratify_combos(
    combos: Sequence[Tuple[int, int]], max_combos: int
) -> Sequence[Tuple[int, int]]:
    """Deterministically subsample combos evenly if exceeding max_combos."""
    if len(combos) <= max_combos:
        return combos
    step = len(combos) / max_combos
    return [combos[int(i * step)] for i in range(max_combos)]
