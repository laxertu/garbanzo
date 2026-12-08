import pytest

from connect4_api.domain.board import Board
from connect4_api.domain.errors import ColumnFullError, GameNotStartedError, GameOverError, NotYourTurnError
from connect4_api.domain.game import Game, GameStatus, Move


def started(game: Game | None = None) -> Game:
    game = game or Game()
    game.start()
    return game


def play(game: Game, *columns: int) -> None:
    for column in columns:
        game.play(game.current_disc, column)


def test_players_alternate_starting_with_disc_1():
    game = started()
    assert game.current_disc == 1
    assert game.play(1, 3) == Move(disc=1, column=3, row=0, color=1)
    assert game.current_disc == 2
    assert game.last_move == Move(disc=1, column=3, row=0, color=1)


def test_playing_out_of_turn():
    with pytest.raises(NotYourTurnError):
        started().play(2, 0)


def test_invalid_move_keeps_the_turn():
    game = started(Game(Board(4, 4)))
    play(game, 0, 0, 0, 0)
    with pytest.raises(ColumnFullError):
        game.play(1, 0)
    assert game.current_disc == 1
    assert len(game.moves) == 4


def test_win():
    game = started()
    play(game, 0, 6, 1, 6, 2, 6, 3)
    assert game.status is GameStatus.WON
    assert game.winner == 1
    assert game.winning_line == [(0, 0), (1, 0), (2, 0), (3, 0)]
    assert game.current_disc == 1, "the turn doesn't pass after the last move"


def test_no_moves_after_the_end():
    game = started()
    play(game, 0, 6, 1, 6, 2, 6, 3)
    with pytest.raises(GameOverError):
        game.play(1, 4)


def test_draw():
    # Columns filled in pairs of rows shifted by one: no line of four anywhere on a 4x4 board
    game = started(Game(Board(4, 4)))
    play(game, 0, 1, 0, 1, 1, 0, 1, 0, 2, 3, 2, 3, 3, 2, 3, 2)
    assert game.status is GameStatus.DRAW
    assert game.winner is None


def test_no_moves_before_the_start():
    with pytest.raises(GameNotStartedError):
        Game().play(1, 0)


def test_cannot_start_twice():
    with pytest.raises(RuntimeError):
        started().start()


def test_abandon_gives_the_win_to_the_opponent():
    game = started()
    play(game, 3)
    game.abandon(2)
    assert game.status is GameStatus.WON
    assert game.winner == 1
    assert game.abandoned_by == 2
    assert game.winning_line == []
    with pytest.raises(GameOverError):
        game.abandon(1)


def test_cannot_abandon_before_the_start():
    with pytest.raises(GameNotStartedError):
        Game().abandon(1)
