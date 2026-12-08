from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from garbanzo.domain.board import Board, Position as Cell
from garbanzo.domain.errors import (ColumnFullError, GameNotStartedError, GameOverError, InvalidColumnError,
                                        NotYourTurnError)
from garbanzo.domain.mods import Mod

FIRST_DISC = 1

Palette = Mapping[int, tuple[int, ...]]
"""Colors each player (disc) owns. Board cells hold colors; a line of four must be of a single color, and wins for
the player who owns that color, whoever dropped it. Wildcards (see the wildcard mod) count as any color, and nobody
owns them."""

Draws = Mapping[int, tuple[int, ...]]
"""For each player (disc), the colors it may have to drop in a turn, as equally likely entries: a color repeated
is likelier. Usually its own colors, but mods may add some of the opponent's."""

CLASSIC_PALETTE: Palette = {1: (1,), 2: (2,)}


class GameStatus(StrEnum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    WON = "won"
    DRAW = "draw"


@dataclass(frozen=True)
class Move:
    disc: int
    column: int
    row: int
    color: int


@dataclass(frozen=True, order=True)
class Alert:
    """An empty cell where a disc of **color** would complete a line. See the threat_alert mod."""
    column: int
    row: int
    color: int


@dataclass(frozen=True)
class Shift:
    """A disc a mod took from the top of a column and dropped on top of another one. See the skyline_shift mod."""
    color: int
    from_column: int
    from_row: int
    to_column: int
    to_row: int
    after_moves: int
    """Moves played when it happened: it followed the last of them."""


@dataclass(frozen=True)
class Position:
    """
    What a player needs to choose a move: a copy of the board, who moves, with which color, and the palette.
    **next_colors** holds, for each player, the color of their next turn (after this one for the player to move),
    already drawn: see :attr:`Game.next_colors`. **draws** is how future colors are drawn, see :attr:`Game.draws`;
    None means each player's own colors, equally likely.
    """
    board: Board
    disc: int
    color: int
    palette: Palette
    next_colors: Mapping[int, int] | None = None
    draws: Draws | None = None


def opponent(disc: int) -> int:
    return 3 - disc


def line_winner(colors: Iterable[int], mover: int, owner: Callable[[int], int]) -> int:
    """
    Who wins when a disc completes lines of **colors** (see :meth:`Board.winning_lines`): each line wins for the owner
    of its color. A wildcard may complete lines of both players at once: then **mover**, who dropped it, wins.
    """
    owners = {owner(color) for color in colors}
    return mover if mover in owners else owners.pop()


class Game:
    """
    A game between disc 1 and disc 2. Disc 1 moves first.

    The game starts with :meth:`start`. :attr:`next_colors` holds, for each player, the color of their next turn:
    colors are announced in advance. When a player's turn begins, its announced color becomes :attr:`current_color`,
    and the color of its following turn is drawn from :attr:`draws`. See :class:`~garbanzo.domain.mods.Mod`.
    """

    def __init__(self, board: Board | None = None, mods: Sequence[Mod] = (), rng: random.Random | None = None):
        self.board = board if board is not None else Board()
        self.mods = list(mods)
        self.rng = rng or random.Random()
        self.palette: Palette = CLASSIC_PALETTE
        self.status = GameStatus.NOT_STARTED
        self.current_disc = FIRST_DISC
        self.winner: int | None = None
        self.winning_line: list[Cell] = []
        self.abandoned_by: int | None = None
        self.moves: list[Move] = []
        self.alerts: list[Alert] = []
        """Set by mods that warn the player to move, e.g. of the opponent's lines about to be completed."""
        self.shifts: list[Shift] = []
        """Discs moved by mods, see :meth:`shift`."""
        for mod in self.mods:
            mod.on_attach(self)
        self.draws: Draws = dict(self.palette)
        self.next_colors: dict[int, int] = {disc: colors[0] for disc, colors in self.palette.items()}
        self.current_color = self.next_colors[FIRST_DISC]

    @property
    def last_move(self) -> Move | None:
        return self.moves[-1] if self.moves else None

    def owner(self, color: int) -> int:
        return next(disc for disc, colors in self.palette.items() if color in colors)

    def position(self) -> Position:
        return Position(self.board.copy(), self.current_disc, self.current_color, dict(self.palette),
                        dict(self.next_colors), dict(self.draws))

    def start(self) -> None:
        if self.status is not GameStatus.NOT_STARTED:
            raise RuntimeError("Game already started")
        self.status = GameStatus.IN_PROGRESS
        for mod in self.mods:
            mod.on_game_start(self)
        self.next_colors = {disc: self._draw(disc) for disc in sorted(self.draws)}
        self._begin_turn()

    def play(self, disc: int, column: int) -> Move:
        if self.status is GameStatus.NOT_STARTED:
            raise GameNotStartedError()
        if self.status is not GameStatus.IN_PROGRESS:
            raise GameOverError()
        if disc != self.current_disc:
            raise NotYourTurnError()

        row = self.board.drop(column, self.current_color)
        move = Move(disc=disc, column=column, row=row, color=self.current_color)
        self.moves.append(move)

        if not self._won(self.board.winning_lines(column), disc):
            if self.board.is_full():
                self.status = GameStatus.DRAW
            else:
                self.current_disc = opponent(disc)

        for mod in self.mods:
            mod.on_move(self, move)
        if self.status is GameStatus.IN_PROGRESS:
            self._begin_turn()
        else:
            for mod in self.mods:
                mod.on_game_over(self)
        return move

    def shift(self, from_column: int, to_column: int) -> Shift:
        """
        Moves the top disc of **from_column** on top of **to_column**: for mods, from :meth:`Mod.on_move`. If the disc
        completes a line, the owner of its color wins (see :func:`line_winner`). Taking a disc away can't complete one.
        """
        if self.status is not GameStatus.IN_PROGRESS:
            raise GameOverError()
        if from_column == to_column:
            raise ValueError("A disc must move to another column")
        if not 0 <= to_column < self.board.columns:
            raise InvalidColumnError(to_column)
        if not self.board.can_drop(to_column):
            raise ColumnFullError(to_column)
        from_row = self.board.height(from_column) - 1
        if from_row < 0:
            raise ValueError(f"Column {from_column} is empty")
        color = self.board.at(from_column, from_row)
        self.board.undo(from_column)
        to_row = self.board.drop(to_column, color)
        shift = Shift(color, from_column, from_row, to_column, to_row, after_moves=len(self.moves))
        self.shifts.append(shift)

        # The shift is part of the last move: if a wildcard completes lines of both players, its player wins
        self._won(self.board.winning_lines(to_column), self.moves[-1].disc if self.moves else self.current_disc)
        return shift

    def abandon(self, disc: int) -> None:
        """**disc** gives up: the opponent wins."""
        if self.status is GameStatus.NOT_STARTED:
            raise GameNotStartedError()
        if self.status is not GameStatus.IN_PROGRESS:
            raise GameOverError()
        self.status = GameStatus.WON
        self.winner = opponent(disc)
        self.abandoned_by = disc
        for mod in self.mods:
            mod.on_game_over(self)

    def _won(self, lines: Mapping[int, list[Cell]], mover: int) -> bool:
        """Ends the game if **lines** were completed by **mover**'s disc. The winning cells are all the winner's lines."""
        if not lines:
            return False
        self.status = GameStatus.WON
        self.winner = line_winner(lines, mover, self.owner)
        self.winning_line = sorted({cell for color, line in lines.items() if self.owner(color) == self.winner
                                    for cell in line})
        return True

    def _draw(self, disc: int) -> int:
        colors = self.draws[disc]
        return colors[0] if len(set(colors)) == 1 else self.rng.choice(colors)

    def _begin_turn(self) -> None:
        self.current_color = self.next_colors[self.current_disc]
        self.next_colors[self.current_disc] = self._draw(self.current_disc)
        for mod in self.mods:
            mod.on_turn_start(self)
        if self.current_color not in self.draws[self.current_disc]:
            raise ValueError(f"Player {self.current_disc} can't be given color {self.current_color}")
        for disc, color in self.next_colors.items():
            if color not in self.draws[disc]:
                raise ValueError(f"Player {disc} can't be given color {color}")
