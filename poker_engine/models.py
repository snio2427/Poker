"""Data models for table state, equity, EV actions, and probability trees."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple

from .cards import HandCategory


class Street(str, Enum):
    PREFLOP = "Preflop"
    FLOP = "Flop"
    TURN = "Turn"
    RIVER = "River"

    @property
    def label_zh(self) -> str:
        return {
            Street.PREFLOP: "翻前 (Preflop)",
            Street.FLOP: "翻牌 (Flop)",
            Street.TURN: "轉牌 (Turn)",
            Street.RIVER: "河牌 (River)",
        }[self]

    @property
    def board_size(self) -> int:
        return {
            Street.PREFLOP: 0,
            Street.FLOP: 3,
            Street.TURN: 4,
            Street.RIVER: 5,
        }[self]


POSITIONS_BY_COUNT: Dict[int, Tuple[str, ...]] = {
    2: ("BTN/SB", "BB"),
    3: ("BTN", "SB", "BB"),
    4: ("CO", "BTN", "SB", "BB"),
    5: ("HJ", "CO", "BTN", "SB", "BB"),
    6: ("UTG", "HJ", "CO", "BTN", "SB", "BB"),
    7: ("UTG", "MP", "HJ", "CO", "BTN", "SB", "BB"),
    8: ("UTG", "UTG+1", "MP", "HJ", "CO", "BTN", "SB", "BB"),
    9: ("UTG", "UTG+1", "UTG+2", "MP", "HJ", "CO", "BTN", "SB", "BB"),
}


@dataclass
class PlayerSeat:
    """Represents a seat around the poker table."""

    seat_index: int
    position: str
    is_hero: bool = False
    is_active: bool = True
    stack_bb: float = 100.0
    archetype: str = "TAG"
    custom_range: Optional[Tuple[str, ...]] = None


@dataclass
class TableState:
    """Complete snapshot of the current Cash Game poker table state."""

    num_players: int = 6
    sb_amount: float = 0.5
    bb_amount: float = 1.0
    hero_seat_index: int = 3
    hero_cards: Tuple[int, ...] = ()
    board_cards: Tuple[int, ...] = ()
    street: Street = Street.FLOP
    pot_bb: float = 10.0
    to_call_bb: float = 0.0
    hero_stack_bb: float = 100.0
    villain_stack_bb: float = 100.0
    rake_pct: float = 5.0
    rake_cap_bb: float = 3.0
    villain_fold_to_cbet_pct: Optional[float] = None
    include_implied_odds: bool = True
    seats: List[PlayerSeat] = field(default_factory=list)

    @property
    def effective_stack_bb(self) -> float:
        """Effective stack between Hero and remaining active opponents."""
        active_stacks = [
            s.stack_bb
            for s in self.seats
            if s.is_active and not s.is_hero and s.stack_bb > 0
        ]
        max_opp = max(active_stacks) if active_stacks else self.villain_stack_bb
        return max(0.0, min(self.hero_stack_bb, max_opp))

    @property
    def active_opponents(self) -> List[PlayerSeat]:
        return [s for s in self.seats if s.is_active and not s.is_hero]

    @property
    def is_hero_ip(self) -> bool:
        """Heuristic check whether Hero acts last (in position) postflop."""
        if not self.seats:
            return True
        positions = POSITIONS_BY_COUNT.get(self.num_players, POSITIONS_BY_COUNT[6])
        # Postflop order: SB, BB, UTG..BTN (BTN is last)
        if len(positions) == 2:
            postflop_order = ("BB", "BTN/SB")
        else:
            postflop_order = ("SB", "BB") + positions[:-2]
        hero_pos = self.seats[self.hero_seat_index].position
        hero_rank = postflop_order.index(hero_pos) if hero_pos in postflop_order else 0
        opp_ranks = [
            postflop_order.index(s.position)
            for s in self.active_opponents
            if s.position in postflop_order
        ]
        if not opp_ranks:
            return True
        return hero_rank > max(opp_ranks)


@dataclass
class OutCard:
    """Single improving out card and what category it upgrades to."""

    card: int
    new_category: HandCategory
    improvement_label: str


@dataclass
class OutsSummary:
    """Summary of outs on Flop or Turn."""

    total_outs: int
    cards: List[OutCard]
    by_label: Dict[str, List[int]]
    turn_hit_pct: float
    river_hit_pct: float


@dataclass
class EquityResult:
    """Win / tie / loss probabilities and final hand distribution."""

    win_pct: float
    tie_pct: float
    lose_pct: float
    equity_pct: float
    method: str  # "Exact" or "Monte Carlo"
    samples: int
    hand_distribution: Dict[HandCategory, float]
    outs: Optional[OutsSummary] = None
    active_opp_combos: int = 0


@dataclass
class ActionEV:
    """Expected value evaluation for a single legal Hero action."""

    action_key: str
    label: str
    bet_size_bb: float
    ev_bb: float
    ev_raw_bb: float
    win_vs_continue_pct: float
    fold_equity_pct: float
    break_even_fold_pct: Optional[float]
    is_best: bool = False
    note: str = ""


@dataclass
class TreeNode:
    """Node in the interactive Win % & Decision Tree."""

    node_id: str
    title: str
    subtitle: str
    branch_prob_pct: float  # Probability of taking this edge from parent (0..100)
    win_pct: float          # Hero conditional equity / win % at this node (0..100)
    ev_bb: Optional[float] = None
    node_type: str = "state"  # "root", "action", "response", "card_bucket", "showdown"
    sample_cards: List[int] = field(default_factory=list)
    children: List["TreeNode"] = field(default_factory=list)


@dataclass
class AnalysisReport:
    """Complete analysis payload consumed by the GUI."""

    equity: EquityResult
    actions: List[ActionEV]
    best_action: ActionEV
    pot_odds_pct: float
    spr: float
    mdf_pct: float
    summary_zh: str
    decision_tree: TreeNode
    outcome_tree: TreeNode
