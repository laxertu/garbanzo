import math
import random

import pytest

from connect4_api.ai import FORCED_WIN_SCORE, NegamaxStrategy, _known_colors, _Search, evaluate
from connect4_api.domain.board import Board
from connect4_api.domain.errors import UnknownModError
from connect4_api.domain.game import Alert, Game, GameStatus, Position, Shift
from connect4_api.domain.mods import Mod
from connect4_api.mods import DualColors, OpponentColors, SkylineShift, ThreatAlert, create_mods

DUAL = DualColors.PALETTE


class ScriptedRng(random.Random):
    """choice() returns the given values in order, so tests decide the colors drawn."""

    def __init__(self, *values):
        super().__init__(0)
        self.values = list(values)

    def choice(self, seq):
        value = self.values.pop(0)
        assert value in seq
        return value


class Recorder(Mod):
    name = "recorder"

    def __init__(self):
        self.calls = []

    def on_attach(self, game):
        self.calls.append("attach")

    def on_game_start(self, game):
        self.calls.append("start")

    def on_turn_start(self, game):
        self.calls.append(f"turn {game.current_disc}")

    def on_move(self, game, move):
        self.calls.append(f"move {move.disc}@{move.column}")

    def on_game_over(self, game):
        self.calls.append(f"over {game.winner}")


def test_hooks_run_when_things_happen():
    recorder = Recorder()
    game = Game(mods=[recorder])
    game.start()
    for column in (0, 6, 1, 6, 2, 6, 3):
        game.play(game.current_disc, column)

    assert recorder.calls == (
        ["attach", "start", "turn 1"]
        + ["move 1@0", "turn 2", "move 2@6", "turn 1", "move 1@1", "turn 2", "move 2@6", "turn 1"]
        + ["move 1@2", "turn 2", "move 2@6", "turn 1", "move 1@3", "over 1"]
    )


def test_mod_cannot_give_a_player_someone_else_color():
    class Thief(Mod):
        name = "thief"

        def on_turn_start(self, game):
            game.current_color = 2

    with pytest.raises(ValueError):
        Game(mods=[Thief()]).start()


def test_registry():
    assert [type(m) for m in create_mods(["dual_colors", "opponent_colors", "dual_colors"])] == [DualColors, OpponentColors]
    with pytest.raises(UnknownModError):
        create_mods(["nope"])


def test_dual_colors_announces_each_player_next_color():
    game = Game(mods=[DualColors()], rng=ScriptedRng(3, 2, 1, 4, 3, 2))
    assert game.palette == DUAL
    game.start()
    # Each player's first color is drawn at the start; the player to move also learns the one of its next turn
    states = [(game.current_color, dict(game.next_colors))]
    for column in (0, 1, 2):
        game.play(game.current_disc, column)
        states.append((game.current_color, dict(game.next_colors)))
    assert states == [
        (3, {1: 1, 2: 2}),  # player 1 plays 3, then 1
        (2, {1: 1, 2: 4}),  # player 2 plays 2, then 4
        (1, {1: 3, 2: 4}),  # player 1 plays the announced 1, then 3
        (4, {1: 3, 2: 2}),  # player 2 plays the announced 4, then 2
    ]
    assert [m.color for m in game.moves] == [3, 2, 1]
    assert game.owner(3) == 1 and game.owner(4) == 2


def test_classic_game_next_colors_are_the_only_ones():
    game = Game()
    game.start()
    assert (game.current_color, game.next_colors) == (1, {1: 1, 2: 2})
    game.play(1, 0)
    assert (game.current_color, game.next_colors) == (2, {1: 1, 2: 2})


def test_mod_cannot_announce_someone_else_color():
    class Thief(Mod):
        name = "thief"

        def on_turn_start(self, game):
            game.next_colors[2] = 1

    with pytest.raises(ValueError):
        Game(mods=[Thief()]).start()


def test_four_of_one_player_in_mixed_colors_do_not_win():
    # Player 1 drops 1, 1, 3, 1 on the bottom row; player 2 plays above
    game = Game(mods=[DualColors()], rng=ScriptedRng(1, 2, 1, 2, 3, 2, 1, 4, 1, 2, 3, 2))
    game.start()
    for column in (0, 0, 1, 1, 2, 2, 3):
        game.play(game.current_disc, column)
    assert game.status is GameStatus.IN_PROGRESS

    game.play(2, 3)  # player 2, color 4
    game.play(1, 4)  # player 1, color 1: 1 1 3 1 1 -> no four of one color
    assert game.status is GameStatus.IN_PROGRESS


def test_four_of_one_color_win():
    game = Game(mods=[DualColors()], rng=ScriptedRng(3, 2, 3, 4, 3, 2, 3, 4, 3))
    game.start()
    for column in (0, 0, 1, 1, 2, 2, 3):
        game.play(game.current_disc, column)
    assert game.status is GameStatus.WON
    assert game.winner == 1
    assert game.last_move.color == 3


def dual(board: Board, disc: int, color: int) -> Position:
    return Position(board=board, disc=disc, color=color, palette=DUAL)


def test_ai_wins_only_with_the_right_color():
    board = Board()
    for column in (0, 1, 2):
        board.drop(column, 1)
    board.drop(6, 2)
    ai = NegamaxStrategy(1, random.Random(0))
    assert ai.choose(dual(board, 1, 1)) == 3
    # With color 3, column 3 doesn't win: at depth 1 all moves but a win score the same, so ties vary
    picks = {NegamaxStrategy(1, random.Random(seed)).choose(dual(board, 1, 3)) for seed in range(20)}
    assert len(picks) > 1


def test_evaluation_ignores_mixed_color_windows():
    mixed = Board()
    for column, color in ((1, 1), (2, 3), (3, 1)):
        mixed.drop(column, color)
    same = Board()
    for column in (1, 2, 3):
        same.drop(column, 1)
    assert evaluate(same, 2, 2, DUAL) < evaluate(mixed, 2, 2, DUAL)



def test_dual_colors_suggests_a_board_but_keeps_the_requested_one():
    assert DualColors.suggested_board == (10, 9)
    game = Game(Board(7, 6), mods=[DualColors()])
    assert (game.board.columns, game.board.rows) == (7, 6)


def test_opponent_double_threat_counts_by_the_chance_of_drawing_its_color():
    # Player 2 (colors 2, 4) has two playable threats in color 2 only: it wins if it draws 2, i.e. half of the times
    board = Board()
    for column, color in ((1, 2), (2, 2), (3, 2), (5, 1), (6, 1)):
        board.drop(column, color)
    score = evaluate(board, 1, 3, DUAL)  # player 1 to move with color 3: no win of its own
    assert -FORCED_WIN_SCORE < score < -FORCED_WIN_SCORE / 4


def test_ai_uses_the_announced_color_of_the_reply():
    # Player 2 threatens column 3, in color 2 only. Player 1 drops color 3 elsewhere instead of blocking.
    board = Board()
    for column, color in ((0, 2), (1, 2), (2, 2), (6, 1)):
        board.drop(column, color)
    search = _Search(board, DUAL)

    def leave_the_threat(*known):
        return search.score_move(6, 1, 3, 1, -math.inf, math.inf, known=known)

    assert leave_the_threat(2) <= -FORCED_WIN_SCORE  # the reply wins
    assert -FORCED_WIN_SCORE < leave_the_threat() < -FORCED_WIN_SCORE / 4  # it wins half of the times
    assert leave_the_threat(4) > -FORCED_WIN_SCORE / 4  # it can't win


def test_position_tells_the_ai_the_colors_already_drawn():
    game = Game(mods=[DualColors()], rng=ScriptedRng(3, 2, 1))
    game.start()
    position = game.position()
    assert (position.color, position.next_colors) == (3, {1: 1, 2: 2})
    assert _known_colors(position) == (2, 1)  # the reply, then player 1's next turn


# Opponent's colors

def test_opponent_colors_gives_the_opponent_color_one_turn_in_four():
    game = Game(mods=[OpponentColors()])
    game.start()
    assert game.draws == {1: (1, 1, 1, 2), 2: (2, 2, 2, 1)}


@pytest.mark.parametrize("order", [(OpponentColors, DualColors), (DualColors, OpponentColors)])
def test_opponent_colors_combine_with_dual_colors_in_any_order(order):
    game = Game(mods=[mod() for mod in order])
    game.start()
    assert game.palette == DUAL
    for disc, (own, theirs) in ((1, ((1, 3), (2, 4))), (2, ((2, 4), (1, 3)))):
        draws = game.draws[disc]
        assert len(draws) == 16
        assert all(draws.count(c) == 6 for c in own) and all(draws.count(c) == 2 for c in theirs)


def test_a_forced_color_is_announced_and_played():
    # Draws: first turns 1 and 2, then player 1's second turn gets 2, player 2's second 2, then 1 and 2
    game = Game(mods=[OpponentColors()], rng=ScriptedRng(1, 2, 2, 2, 1, 2))
    game.start()
    assert (game.current_color, game.next_colors) == (1, {1: 2, 2: 2})
    game.play(1, 0)
    game.play(2, 6)
    assert game.current_color == 2
    assert game.play(1, 1).color == 2
    assert game.owner(2) == 2


def test_four_in_a_row_win_for_the_owner_of_the_color():
    # Player 2 drops 2 in columns 0-2; player 1 drops 1 in columns 6-4, then is forced to drop 2 in column 3
    game = Game(mods=[OpponentColors()], rng=ScriptedRng(1, 2, 1, 2, 1, 2, 2, 2, 1))
    game.start()
    for column in (6, 0, 5, 1, 4, 2):
        game.play(game.current_disc, column)
    assert (game.current_disc, game.current_color) == (1, 2)
    game.play(1, 3)
    assert game.status is GameStatus.WON
    assert game.winner == 2
    assert game.winning_line == [(0, 0), (1, 0), (2, 0), (3, 0)]


def opponent_colors(board: Board, disc: int, color: int) -> Position:
    draws = {1: (1, 1, 1, 2), 2: (2, 2, 2, 1)}
    return Position(board=board, disc=disc, color=color, palette={1: (1,), 2: (2,)}, draws=draws)


def test_ai_forced_to_drop_the_opponent_color_does_not_complete_their_line():
    board = Board()
    for column in (0, 1, 2):
        board.drop(column, 2)
    for seed in range(10):
        assert NegamaxStrategy(1, random.Random(seed)).choose(opponent_colors(board, 1, 2)) != 3


def test_ai_wins_with_a_line_the_opponent_cannot_avoid():
    # Player 1 to move with color 1 completes its own line
    board = Board()
    for column in (0, 1, 2):
        board.drop(column, 1)
    assert NegamaxStrategy(2, random.Random(0)).choose(opponent_colors(board, 1, 1)) == 3


def test_opponent_double_threat_counts_only_when_it_draws_its_own_color():
    # Player 2 has two playable threats in color 2: it wins next turn unless it's given color 1 (one in four)
    board = Board()
    for column, color in ((1, 2), (2, 2), (3, 2), (5, 1), (6, 1)):
        board.drop(column, color)
    draws = {1: (1, 1, 1, 2), 2: (2, 2, 2, 1)}
    score = evaluate(board, 1, 1, {1: (1,), 2: (2,)}, draws=draws)
    assert -FORCED_WIN_SCORE < score < -FORCED_WIN_SCORE * 0.7


def test_a_single_threat_cannot_be_blocked_with_its_own_color():
    # Red (player 1) threatens e1 only. Player 2 blocks it with yellow, but forced to drop red it can't
    board = Board()
    for column, color in ((0, 2), (1, 1), (2, 1), (3, 1), (6, 2), (6, 2)):
        board.drop(column, color)
    palette, draws = {1: (1,), 2: (2,)}, {1: (1, 1, 1, 2), 2: (2, 2, 2, 1)}
    assert evaluate(board, 2, 2, palette, draws=draws) > -FORCED_WIN_SCORE / 4
    assert evaluate(board, 2, 1, palette, draws=draws) <= -FORCED_WIN_SCORE * 0.75


def test_ai_forced_to_drop_the_opponent_color_keeps_it_away_from_their_lines():
    # From a real game, both mods on 15x12. Player 2 must drop red: on f2, e1, h4 or i3 it would give red a pair with
    # playable ends or a three; g and j lose at once. Searching 3 moves ahead, as hard does on this board.
    rows = [[0] * 15 for _ in range(12)]
    for column, row, color in ((5, 0, 2), (6, 0, 1), (7, 0, 1), (8, 0, 2), (6, 1, 3), (7, 1, 2), (8, 1, 1),
                               (6, 2, 1), (7, 2, 1)):
        rows[11 - row][column] = color
    game = Game(Board(15, 12), mods=[DualColors(), OpponentColors()])
    game.start()
    position = Position(Board.from_rows(rows), 2, 1, game.palette, {1: 1, 2: 4}, game.draws)
    for seed in range(3):
        assert NegamaxStrategy(5, random.Random(seed)).choose(position) not in (4, 5, 6, 7, 8, 9)


# Threat alert

def test_threat_alert_lists_the_opponent_cells_for_the_player_to_move():
    game = Game(mods=[ThreatAlert()])
    game.start()
    for column in (0, 6, 1, 6, 2):  # red a, b, c: player 2 to move
        game.play(game.current_disc, column)
    assert game.alerts == [Alert(3, 0, 1)]
    game.play(2, 6)  # yellow g1-g3: red to move, yellow threatens g4; red's own d1 isn't an alert
    assert game.alerts == [Alert(6, 3, 2)]
    game.play(1, 3)  # red wins
    assert game.status is GameStatus.WON and game.alerts == []


def test_threat_alert_warns_about_the_opponent_colors_only():
    # With both colors mods, red's purple line is an alert for player 2 whatever color player 2 holds
    game = Game(mods=[DualColors(), OpponentColors(), ThreatAlert()], rng=ScriptedRng(3, 2, 3, 2, 3, 2, 3, 2))
    game.start()
    for column in (0, 6, 1, 5, 2):
        game.play(game.current_disc, column)
    assert game.alerts == [Alert(3, 0, 3)]


# Skyline shift

def test_skyline_shift_moves_a_top_disc_every_four_moves():
    game = Game(mods=[SkylineShift()], rng=ScriptedRng(6, 3))
    game.start()
    for column in (0, 6, 0):
        game.play(game.current_disc, column)
    assert game.shifts == []
    game.play(2, 6)  # 4th move: yellow from the top of g moves onto d
    assert game.shifts == [Shift(color=2, from_column=6, from_row=1, to_column=3, to_row=0, after_moves=4)]
    assert game.board.height(6) == 1 and game.board.at(3, 0) == 2
    assert game.status is GameStatus.IN_PROGRESS and game.current_disc == 1


def test_skyline_shift_can_win_for_the_owner_of_the_moved_color():
    # Red a1-c1, and a red disc on g1: moving it to d1 after the 4th move completes red's four
    board = Board.from_rows([[0] * 7] * 5 + [[1, 1, 1, 0, 2, 2, 1]])
    game = Game(board, mods=[SkylineShift()], rng=ScriptedRng(6, 3))
    game.start()
    for column in (4, 5, 4, 5):
        game.play(game.current_disc, column)
    assert game.status is GameStatus.WON and game.winner == 1
    assert game.winning_line == [(0, 0), (1, 0), (2, 0), (3, 0)]


def test_shift_needs_another_column_with_room():
    game = Game()
    game.start()
    game.play(1, 0)
    with pytest.raises(ValueError):
        game.shift(0, 0)
    with pytest.raises(ValueError):
        game.shift(1, 0)  # empty column
    game.shift(0, 2)
    assert game.board.at(2, 0) == 1 and game.board.height(0) == 0
