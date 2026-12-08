import random

import pytest

from garbanzo.ai import FORCED_WIN_SCORE, NegamaxStrategy, evaluate
from garbanzo.domain.board import WILDCARD
from garbanzo.domain.game import Game, GameStatus, Position
from garbanzo.mods import DualColors, Wildcard
from tests.helpers import ScriptedRng, board_from

CLASSIC = {1: (1,), 2: (2,)}
DRAWS = {1: (1,) * 7 + (WILDCARD,), 2: (2,) * 7 + (WILDCARD,)}


# Board


@pytest.mark.parametrize("column", [0, 2, 3])
def test_a_wildcard_counts_as_the_color_of_the_line(column):
    board = board_from("""
        . . . .
        . . . .
        . . . .
        X X * X
    """)
    assert board.winning_lines(column) == {1: [(0, 0), (1, 0), (2, 0), (3, 0)]}


def test_a_wildcard_may_complete_lines_of_two_colors():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        X X X * O O O
    """)
    assert board.winning_lines(3) == {1: [(0, 0), (1, 0), (2, 0), (3, 0)], 2: [(3, 0), (4, 0), (5, 0), (6, 0)]}


def test_wildcards_alone_make_no_line():
    board = board_from("""
        . . . .
        . . . .
        . . . .
        * * * *
    """)
    assert board.winning_lines(3) == {}


def test_a_line_must_be_of_one_color_around_the_wildcard():
    board = board_from("""
        . . . .
        . . . .
        . . . .
        X X * O
    """)
    assert board.winning_lines(2) == {}


def test_completions_count_wildcards_as_the_color_of_the_run():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        X * . X * * *
    """)
    # X * _ X completes in the gap; the run of wildcards only is left out
    assert board.completions() == {(2, 0): {1}}


# Game


def test_about_one_turn_in_eight_is_a_wildcard():
    game = Game(mods=[Wildcard()])
    game.start()
    assert game.draws == DRAWS


def test_the_wildcard_keeps_its_share_with_dual_colors():
    game = Game(mods=[DualColors(), Wildcard()])
    game.start()
    assert all(colors.count(WILDCARD) / len(colors) == 1 / 8 for colors in game.draws.values())


def test_a_wildcard_is_announced_and_played():
    # First turns 1 and 2, then player 1's second turn gets the wildcard
    game = Game(mods=[Wildcard()], rng=ScriptedRng(1, 2, WILDCARD, 2, 1, 2))
    game.start()
    assert game.next_colors == {1: WILDCARD, 2: 2}
    game.play(1, 0)
    game.play(2, 6)
    assert game.current_color == WILDCARD
    assert game.play(1, 1).color == WILDCARD


def wildcard_turn(picture: str, disc: int) -> Game:
    game = Game(board_from(picture), mods=[Wildcard()], rng=random.Random(0))
    game.start()
    game.current_disc, game.current_color = disc, WILDCARD
    return game


def test_a_wildcard_completes_the_line_of_its_player():
    game = wildcard_turn("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        O O O . . . .
        X X X . . . .
    """, 1)
    game.play(1, 3)
    assert (game.status, game.winner) == (GameStatus.WON, 1)
    assert game.winning_line == [(0, 0), (1, 0), (2, 0), (3, 0)]


def test_a_wildcard_in_the_opponents_line_makes_them_win():
    game = wildcard_turn("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . O O O
    """, 1)
    game.play(1, 3)
    assert (game.status, game.winner) == (GameStatus.WON, 2)


@pytest.mark.parametrize("disc, line", [(1, [(0, 0), (1, 0), (2, 0), (3, 0)]), (2, [(3, 0), (4, 0), (5, 0), (6, 0)])])
def test_a_wildcard_completing_both_lines_wins_for_its_player(disc, line):
    game = wildcard_turn("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        X X X . O O O
    """, disc)
    game.play(disc, 3)
    assert (game.winner, game.winning_line) == (disc, line)


def test_a_disc_of_a_color_completes_a_line_with_wildcards():
    game = Game(board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        * * O . . . .
    """), mods=[Wildcard()], rng=ScriptedRng(1, 2, 1, 2))
    game.start()
    game.play(1, 6)
    game.play(2, 3)
    assert (game.status, game.winner) == (GameStatus.WON, 2)


# AI


def wildcard_position(picture: str, disc: int) -> Position:
    return Position(board_from(picture), disc, WILDCARD, CLASSIC, draws=DRAWS)


def test_ai_completes_its_line_with_a_wildcard():
    position = wildcard_position("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        X X X . . . .
    """, 1)
    assert NegamaxStrategy(2, random.Random(0)).choose(position) == 3


def test_ai_does_not_drop_a_wildcard_in_the_opponents_line():
    picture = """
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        O O O . . . .
    """
    for seed in range(10):
        assert NegamaxStrategy(2, random.Random(seed)).choose(wildcard_position(picture, 1)) != 3


def test_evaluation_sees_lines_made_with_wildcards():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        X * X . . . .
    """)
    assert evaluate(board, 1, 1, CLASSIC, draws=DRAWS) == FORCED_WIN_SCORE


def test_a_wildcard_cannot_block_a_threat():
    # Player 2 threatens d1 only: player 2 blocks it with its own color, but not with a wildcard
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        O O O . . . X
    """)
    assert evaluate(board, 1, 1, CLASSIC, draws=DRAWS) > -FORCED_WIN_SCORE / 4
    assert evaluate(board, 1, WILDCARD, CLASSIC, draws=DRAWS) <= -FORCED_WIN_SCORE * 7 / 8
