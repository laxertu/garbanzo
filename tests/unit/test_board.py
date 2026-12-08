import pytest

from garbanzo.domain.board import Board
from garbanzo.domain.errors import ColumnFullError, InvalidColumnError
from tests.helpers import board_from


def test_discs_stack_from_the_bottom():
    board = Board(columns=4, rows=4)
    assert board.drop(1, 1) == 0
    assert board.drop(1, 2) == 1
    assert board.to_rows() == [
        [0, 0, 0, 0],
        [0, 0, 0, 0],
        [0, 2, 0, 0],
        [0, 1, 0, 0],
    ]


@pytest.mark.parametrize("column", [-1, 7])
def test_drop_outside_the_board(column):
    with pytest.raises(InvalidColumnError):
        Board().drop(column, 1)


def test_drop_in_full_column():
    board = Board(columns=4, rows=4)
    for disc in (1, 2, 1, 2):
        board.drop(0, disc)
    assert not board.can_drop(0)
    assert board.legal_moves() == [1, 2, 3]
    with pytest.raises(ColumnFullError):
        board.drop(0, 1)


@pytest.mark.parametrize("columns, rows", [(3, 6), (7, 25)])
def test_size_limits(columns, rows):
    with pytest.raises(ValueError):
        Board(columns, rows)


def test_full_board():
    board = Board(columns=4, rows=4)
    for column in range(4):
        for _ in range(4):
            board.drop(column, 1)
    assert board.is_full()
    assert board.legal_moves() == []


def test_undo_restores_state():
    board = Board()
    board.drop(3, 1)
    board.undo(3)
    assert board.disc_count == 0
    assert board.to_rows() == Board().to_rows()


def test_copy_is_independent():
    board = Board()
    clone = board.copy()
    clone.drop(0, 1)
    assert board.disc_count == 0
    assert clone.at(0, 0) == 1


def test_from_rows_rejects_floating_discs():
    with pytest.raises(ValueError):
        Board.from_rows([[1, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]])


@pytest.mark.parametrize("picture, column, expected", [
    pytest.param("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        O O O . . . .
        X X X X . . .
    """, 3, [(0, 0), (1, 0), (2, 0), (3, 0)], id="horizontal"),
    pytest.param("""
        . . . . . . .
        . . . . . . .
        X . . . . . .
        X O . . . . .
        X O . . . . .
        X O . . . . .
    """, 0, [(0, 0), (0, 1), (0, 2), (0, 3)], id="vertical"),
    pytest.param("""
        . . . . . . .
        . . . . . . .
        . . . X . . .
        . . X O . . .
        . X O O . . .
        X O O X . . .
    """, 3, [(0, 0), (1, 1), (2, 2), (3, 3)], id="rising diagonal"),
    pytest.param("""
        . . . . . . .
        . . . . . . .
        O . . . . . .
        X O . . . . .
        X X O . . . .
        X X X O . . .
    """, 0, [(0, 3), (1, 2), (2, 1), (3, 0)], id="falling diagonal"),
    pytest.param("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        O O O . O O .
        X X X X X O .
    """, 3, [(0, 0), (1, 0), (2, 0), (3, 0), (4, 0)], id="line of five, checked from the middle"),
])
def test_winning_line(picture, column, expected):
    assert list(board_from(picture).winning_lines(column).values()) == [expected]


def test_no_winning_line():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        O O O . . . .
        X X X . X . .
    """)
    assert board.winning_lines(4) == {}
    assert board.winning_lines(5) == {}  # empty column


def test_completions_find_ends_and_gaps_of_one_color():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        X X . X O O O
    """)
    # X X _ X completes in the gap; O O O is closed by X on one side and the edge on the other
    assert board.completions() == {(2, 0): {1}}


def test_completions_ignore_mixed_windows():
    board = board_from("""
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        . . . . . . .
        X X O . . . .
    """)
    assert board.completions() == {}
