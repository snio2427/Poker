"""Unit tests for equity simulation, outs, EV recommender, and Win % tree."""

import unittest

from poker_engine import (
    PlayerSeat,
    Street,
    TableState,
    analyze_equity_and_outs,
    analyze_table,
    parse_cards,
)
from poker_engine.ev_engine import apply_rake


class TestEquityAndEV(unittest.TestCase):
    def test_preflop_aa_vs_kk_benchmark(self):
        hero = parse_cards("As Ah")
        res = analyze_equity_and_outs(
            hero_cards=hero,
            board_cards=[],
            opp_ranges=[("KK",)],
            samples=8000,
            seed=123,
        )
        # AA vs KK theoretical equity is ~81.9%
        self.assertGreater(res.equity_pct, 79.0)
        self.assertLess(res.equity_pct, 84.5)

    def test_preflop_aks_vs_qq_benchmark(self):
        hero = parse_cards("As Ks")
        res = analyze_equity_and_outs(
            hero_cards=hero,
            board_cards=[],
            opp_ranges=[("QQ",)],
            samples=8000,
            seed=456,
        )
        # AKs vs QQ theoretical equity is ~46%
        self.assertGreater(res.equity_pct, 43.0)
        self.assertLess(res.equity_pct, 49.0)

    def test_flop_flush_draw_outs_and_river_exact(self):
        # Hero has nut flush draw (As Ks) on 9s 4s 2d -> 9 spades outs (+ 6 overcard outs = 15? Wait:
        # 7 remaining spades (9s,4s on board, As,Ks in hand -> 9 spades left!) + 3 Aces + 3 Kings = 15 outs!)
        hero = parse_cards("As Ks")
        board = parse_cards("9s 4s 2d")
        res = analyze_equity_and_outs(
            hero_cards=hero,
            board_cards=board,
            opp_ranges=[("QQ",)],
            samples=6000,
            seed=789,
        )
        self.assertIsNotNone(res.outs)
        self.assertEqual(res.outs.total_outs, 15)
        # 9 flush outs + 6 A/K outs -> Turn hit = 15/47 * 100 ≈ 31.9%
        self.assertAlmostEqual(res.outs.turn_hit_pct, (15 / 47) * 100.0, places=2)

    def test_river_exact_showdown_and_ev_math(self):
        # Hero holds top set Aces on Ah Kd 7c 4s 2d vs villain QQ only -> 100% equity
        state = TableState(
            num_players=2,
            hero_seat_index=0,
            hero_cards=tuple(parse_cards("As Ac")),
            board_cards=tuple(parse_cards("Ah Kd 7c 4s 2d")),
            street=Street.RIVER,
            pot_bb=20.0,
            to_call_bb=10.0,
            hero_stack_bb=50.0,
            villain_stack_bb=50.0,
            rake_pct=5.0,
            rake_cap_bb=3.0,
            include_implied_odds=False,
            seats=[
                PlayerSeat(0, "BTN/SB", is_hero=True, is_active=True, stack_bb=50.0),
                PlayerSeat(1, "BB", is_hero=False, is_active=True, stack_bb=50.0, custom_range=("QQ",)),
            ],
        )
        report = analyze_table(state, samples=4000, seed=10)
        self.assertEqual(report.equity.method, "Exact")
        self.assertAlmostEqual(report.equity.win_pct, 100.0, places=4)
        self.assertAlmostEqual(report.pot_odds_pct, (10.0 / 30.0) * 100.0, places=3)

        call_act = next(a for a in report.actions if a.action_key == "CALL")
        expected_net_pot = apply_rake(30.0, 5.0, 3.0, True)  # 30 - 1.5 = 28.5
        self.assertAlmostEqual(call_act.ev_raw_bb, expected_net_pot - 10.0, places=3)

        # Best play with the nuts on the river should NOT be Fold
        self.assertNotEqual(report.best_action.action_key, "FOLD")
        self.assertGreater(report.best_action.ev_bb, 15.0)

    def test_outcome_tree_branch_probabilities_sum_to_100(self):
        for street, board_str in [
            (Street.PREFLOP, ""),
            (Street.FLOP, "Qs 7s 2d"),
            (Street.TURN, "Qs 7s 2d 9c"),
            (Street.RIVER, "Qs 7s 2d 9c 3h"),
        ]:
            state = TableState(
                num_players=6,
                hero_seat_index=3,
                hero_cards=tuple(parse_cards("As Ks")),
                board_cards=tuple(parse_cards(board_str)),
                street=street,
                pot_bb=12.0,
                to_call_bb=4.0,
                hero_stack_bb=96.0,
                villain_stack_bb=96.0,
                seats=[
                    PlayerSeat(0, "UTG", is_active=False),
                    PlayerSeat(1, "HJ", is_active=False),
                    PlayerSeat(2, "CO", is_active=True, stack_bb=96.0, archetype="TAG"),
                    PlayerSeat(3, "BTN", is_hero=True, is_active=True, stack_bb=96.0),
                    PlayerSeat(4, "SB", is_active=False),
                    PlayerSeat(5, "BB", is_active=False),
                ],
            )
            report = analyze_table(state, samples=3000, seed=99)
            children = report.outcome_tree.children
            self.assertGreater(len(children), 0, msg=f"No outcome children on {street}")
            prob_sum = sum(ch.branch_prob_pct for ch in children)
            self.assertAlmostEqual(prob_sum, 100.0, places=4, msg=f"Sum mismatch on {street}")


if __name__ == "__main__":
    unittest.main()
