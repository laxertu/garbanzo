import random

import pytest

from connect4_api.ai import FORCED_WIN_SCORE, Level, NegamaxStrategy, evaluate
from connect4_api.domain.board import Board
from connect4_api.domain.game import CLASSIC_PALETTE, Game, GameStatus, Position
from tests.helpers import board_from

ALL_DEPTHS = pytest.mark.parametrize("depth", [1, 2, 4, 6])


def strategy(depth: int) -> NegamaxStrategy:
    return NegamaxStrategy(depth, random.Random(42))


def classic(board: Board, disc: int) -> Position:
    return Position(board=board, disc=disc, color=disc, palette=CLASSIC_PALETTE)


@ALL_DEPTHS
def test_takes_the_win(depth):
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . O O O . . .
        . X X X . . O
    """)
    # X wins on column 0 or 4
    assert strategy(depth).choose(classic(board, 1)) in (0, 4)


@pytest.mark.parametrize("depth", [2, 4, 6])
def test_blocks_the_opponent(depth):
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        O . . . . . .
        O . . . . . .
        O X X . . . .
    """)
    assert strategy(depth).choose(classic(board, 1)) == 0


def test_prefers_winning_now_over_later():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        X . . . . . .
        X . . . . . .
        X O O . . O .
    """)
    assert strategy(6).choose(classic(board, 1)) == 0


def test_does_not_modify_the_board():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . O . . .
        . . X X . . .
    """)
    position = classic(board, 1)
    strategy(4).choose(position)
    assert position.board.to_rows() == board.to_rows()


def test_only_legal_moves():
    board = Board(4, 4)
    for column in (0, 1, 3):
        for disc in (1, 2, 2, 1):
            board.drop(column, disc)
    assert strategy(4).choose(classic(board, 1)) == 2


def test_full_board_has_no_move():
    board = Board(4, 4)
    for column in range(4):
        for disc in (1, 2, 1, 2):
            board.drop(column, disc)
    with pytest.raises(ValueError):
        strategy(2).choose(classic(board, 1))


def test_evaluation_favours_open_threats():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        O . X X X . O
    """)
    assert evaluate(board, 1, 1, CLASSIC_PALETTE) > 0
    assert evaluate(board, 2, 2, CLASSIC_PALETTE) < 0


def test_strong_beats_weak():
    wins = 0
    for seed in range(4):
        rng = random.Random(seed)
        players = {1: NegamaxStrategy.for_level(Level.HARD, rng, time_budget=None),
                   2: NegamaxStrategy.for_level(Level.EASY, rng, time_budget=None)}
        if seed % 2:
            players = {1: players[2], 2: players[1]}
        strong = 1 if seed % 2 == 0 else 2
        game = Game()
        game.start()
        while game.status is GameStatus.IN_PROGRESS:
            game.play(game.current_disc, players[game.current_disc].choose(game.position()))
        wins += game.winner == strong
    assert wins >= 3


def test_depth_must_be_positive():
    with pytest.raises(ValueError):
        NegamaxStrategy(0)


def test_time_budget_bounds_thinking_on_big_boards():
    import time

    ai = NegamaxStrategy(depth=12, rng=random.Random(0), time_budget=0.2)
    start = time.perf_counter()
    column = ai.choose(classic(Board(24, 24), 1))
    assert time.perf_counter() - start < 2
    assert 0 <= column < 24
    assert 1 <= ai.last_depth < 12


def test_without_budget_searches_the_full_depth():
    ai = NegamaxStrategy(depth=3, rng=random.Random(0))
    ai.choose(classic(Board(), 1))
    assert ai.last_depth == 3


def test_levels_have_a_time_budget():
    assert NegamaxStrategy.for_level(Level.HARD).time_budget is not None


def test_side_to_move_with_a_playable_threat_wins():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        O O . . . . .
        X X X . . . O
    """)
    assert evaluate(board, 1, 1, CLASSIC_PALETTE) == FORCED_WIN_SCORE


def test_open_three_is_a_lost_position_for_the_other_side():
    # O has _OOO_ with both ends playable: X can block only one
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . X
        X . O O O . X
    """)
    assert evaluate(board, 1, 1, CLASSIC_PALETTE) < -FORCED_WIN_SCORE / 2


def test_open_three_with_floating_ends_is_only_a_strong_threat():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . O O O . .
        X . X O X . X
    """)
    # O's threats at columns 1 and 5 need a disc below first: not lost yet, but clearly bad for X
    assert -FORCED_WIN_SCORE / 2 < evaluate(board, 1, 1, CLASSIC_PALETTE) < 0


@pytest.mark.parametrize("depth", [1, 2, 4])
def test_stops_an_open_three_before_it_happens(depth):
    # O O with room on both sides: O would play 1 or 4 next and make an open three
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        X . O O . . X
    """)
    choices = {strategy_seeded(depth, seed).choose(classic(board, 1)) for seed in range(10)}
    assert choices <= {1, 4}


def test_evaluation_is_symmetric_without_threats():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . O . . .
        . X X O X . .
    """)
    assert evaluate(board, 1, 1, CLASSIC_PALETTE) == -evaluate(board, 2, 2, CLASSIC_PALETTE)


def test_equally_good_moves_are_chosen_at_random():
    # On an even board the two central columns are equivalent
    choices = {strategy_seeded(2, seed).choose(classic(Board(6, 6), 1)) for seed in range(20)}
    assert choices == {2, 3}


def strategy_seeded(depth: int, seed: int) -> NegamaxStrategy:
    return NegamaxStrategy(depth, random.Random(seed))
