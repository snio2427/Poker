"""Unit tests for the fast bitmask 5/6/7-card hand evaluator."""

import random
import unittest

from poker_engine.cards import ALL_CARDS, HandCategory, parse_cards
from poker_engine.evaluator import (
    evaluate_5cards,
    evaluate_7cards_bruteforce,
    evaluate_cards,
    score_category,
)


class TestEvaluator(unittest.TestCase):
    def test_all_nine_categories_strictly_ordered(self):
        hands = [
            ("HIGH_CARD", "As Kd Jh 8c 4s 3d 2c", HandCategory.HIGH_CARD),
            ("ONE_PAIR", "As Ad Jh 8c 4s 3d 2c", HandCategory.ONE_PAIR),
            ("TWO_PAIR", "As Ad Kh Kc 4s 3d 2c", HandCategory.TWO_PAIR),
            ("TRIPS", "As Ad Ah 8c 4s 3d 2c", HandCategory.THREE_OF_A_KIND),
            ("WHEEL_STRAIGHT", "As 2d 3h 4c 5s Kd 9c", HandCategory.STRAIGHT),
            ("BROADWAY_STRAIGHT", "As Kd Qh Jc Ts 2d 3c", HandCategory.STRAIGHT),
            ("FLUSH", "As Js 9s 4s 2s Kd Qc", HandCategory.FLUSH),
            ("FULL_HOUSE", "As Ad Ah Kc Ks 3d 2c", HandCategory.FULL_HOUSE),
            ("QUADS", "As Ad Ah Ac Ks 3d 2c", HandCategory.FOUR_OF_A_KIND),
            ("WHEEL_SF", "As 2s 3s 4s 5s Kd Qc", HandCategory.STRAIGHT_FLUSH),
            ("ROYAL_FLUSH", "As Ks Qs Js Ts 2d 3c", HandCategory.STRAIGHT_FLUSH),
        ]

        scores = []
        for name, card_str, expected_cat in hands:
            cards = parse_cards(card_str)
            sc = evaluate_cards(cards)
            self.assertEqual(score_category(sc), expected_cat, msg=f"{name} category mismatch")
            scores.append((name, sc))

        for i in range(len(scores) - 1):
            n1, s1 = scores[i]
            n2, s2 = scores[i + 1]
            self.assertLess(s1, s2, msg=f"Expected {n1} < {n2}")

    def test_three_pairs_picks_highest_two_and_third_pair_kicker(self):
        # AA KK QQ 2 -> AA KK with Q kicker beats AA KK 9 8 2 (9 kicker)
        h_three_pairs = parse_cards("As Ad Kh Kc Qs Qd 2c")
        h_two_pairs_9 = parse_cards("As Ad Kh Kc 9s 8d 2c")
        self.assertGreater(evaluate_cards(h_three_pairs), evaluate_cards(h_two_pairs_9))
        self.assertEqual(evaluate_cards(h_three_pairs), evaluate_7cards_bruteforce(h_three_pairs))

    def test_two_trips_picks_higher_trips_and_lower_as_pair(self):
        h_kkk_qqq = parse_cards("Ks Kd Kh Qs Qd Qh 2c")
        h_qqq_kkk = parse_cards("Qs Qd Qh Ks Kd 2c 3c")
        self.assertGreater(evaluate_cards(h_kkk_qqq), evaluate_cards(h_qqq_kkk))
        self.assertEqual(evaluate_cards(h_kkk_qqq), evaluate_7cards_bruteforce(h_kkk_qqq))

    def test_random_5000_seven_card_hands_match_bruteforce(self):
        rng = random.Random(20261206)
        for _ in range(5000):
            hand = rng.sample(ALL_CARDS, 7)
            fast_score = evaluate_cards(hand)
            oracle_score = evaluate_7cards_bruteforce(hand)
            self.assertEqual(fast_score, oracle_score)

    def test_5card_and_6card_inputs(self):
        c5 = parse_cards("As Ks Qs Js Ts")
        c6 = parse_cards("As Ks Qs Js Ts 2d")
        self.assertEqual(evaluate_5cards(c5), evaluate_cards(c5))
        self.assertEqual(evaluate_cards(c5), evaluate_cards(c6))


if __name__ == "__main__":
    unittest.main()
