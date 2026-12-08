"""
Computer players: negamax with alpha-beta pruning over a threat-based heuristic.

The evaluation looks at every window of four cells. A window holding three discs of one color and an empty cell makes
that cell a *threat*: dropping that color there wins. Threats that can be played right now decide the position:
the side to move wins by playing one, and an opponent with two of them (e.g. an open three, ``_XXX_``) can't be
stopped, as only one can be blocked. Those positions score close to a win. Other threats, pairs and central discs
add positional value.

Lines must be of a single color, and win for the owner of the color. A wildcard counts as any color, so it can
complete a line but can't block one. When a player may be given several colors (see mods: their own, the opponent's,
a wildcard), the color of their future turns is random: the search then averages over the
possible colors, weighted by their chance (expectiminimax). Pruning can't cross those chance nodes,
so the search goes less deep to keep a similar speed. Colors already drawn (``Position.next_colors``: the
opponent's reply and the player's following turn) are not chance nodes.

Search is iterative deepening: one move ahead, then two, up to the level's depth. With a time budget, the deepest
completed search decides, so big boards (see mods) don't make the AI hang.
"""
from __future__ import annotations

import math
import random
import time
from collections import Counter
from collections.abc import Mapping
from enum import StrEnum
from functools import cache
from typing import Protocol

from garbanzo.domain.board import CONNECT, DIRECTIONS, EMPTY, WILDCARD, Board, Position as Cell
from garbanzo.domain.game import Draws, Palette, Position, line_winner, opponent

WIN_SCORE = 1_000_000
"""A line completed in the search. Sooner wins score a little more."""
FORCED_WIN_SCORE = WIN_SCORE // 2
"""A win the evaluation sees coming one or two moves ahead, see :func:`evaluate`."""
THREAT_SCORE = 30
"""A cell that completes a line once it can be played."""
PAIR_SCORE = 3
"""Two discs of a color in a window whose other cells are empty."""
NEAR_PAIR_SCORE = 6
"""Added to a pair for each of its empty cells that can be played now; half of it when one disc is missing below.
A pair that can grow into a threat soon is worth much more than one whose cells are far up the board."""
CENTER_SCORE = 2
"""A disc in a central column: it belongs to the most windows."""

CHANCE_DEPTH_PENALTY = 2


class Level(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


DEPTHS = {Level.EASY: 2, Level.MEDIUM: 4, Level.HARD: 6}
TIME_BUDGET_SECONDS = 2.0
"""Default thinking time of the AI levels."""


class _OutOfTime(Exception):
    pass


class MoveStrategy(Protocol):
    def choose(self, position: Position) -> int:
        """Column to play. May modify ``position.board``, which is a copy."""
        ...


@cache
def _windows(columns: int, rows: int) -> tuple[tuple[Cell, ...], ...]:
    """Every run of CONNECT cells in the grid: the places where a line can be made."""
    result = []
    for c in range(columns):
        for r in range(rows):
            for dc, dr in DIRECTIONS:
                end_c, end_r = c + dc * (CONNECT - 1), r + dr * (CONNECT - 1)
                if 0 <= end_c < columns and 0 <= end_r < rows:
                    result.append(tuple((c + dc * i, r + dr * i) for i in range(CONNECT)))
    return tuple(result)


@cache
def _center_first(columns: int) -> tuple[int, ...]:
    center = (columns - 1) / 2
    return tuple(sorted(range(columns), key=lambda c: abs(c - center)))


def owners(palette: Palette) -> dict[int, int]:
    """Color -> disc. Nobody owns the wildcard."""
    return {color: disc for disc, colors in palette.items() for color in colors}


def chances(draws: Draws) -> dict[int, tuple[tuple[int, float], ...]]:
    """Disc -> (color, probability) of the colors it may be given, most likely first."""
    return {disc: tuple((color, n / len(colors)) for color, n in Counter(colors).most_common())
            for disc, colors in draws.items()}


@cache
def _central_columns(columns: int) -> tuple[int, ...]:
    return (columns // 2,) if columns % 2 else (columns // 2 - 1, columns // 2)


def evaluate(
        board: Board, disc: int, color: int, palette: Palette, owner: Mapping[int, int] | None = None,
        draws: Draws | None = None,
) -> float:
    """
    Static score of a position where **disc** is to move with **color**, from **disc**'s point of view. **draws**
    defaults to each player's own colors.

    - **disc** can complete a line of its own now: :data:`FORCED_WIN_SCORE`. With a wildcard, any line of theirs.
    - Otherwise, if the opponent has two playable threats of a color of theirs, they win next turn whatever **disc**
      blocks: :data:`-FORCED_WIN_SCORE`, scaled by the chance the opponent draws that color. One threat is enough
      when **color** is that color (a mod forces it on **disc**) or a wildcard: that disc in the threat completes their
      line, so **disc** can't block. An opponent who draws a wildcard counts the threats of all their colors.
    - Otherwise, threats, pairs and central discs are counted for each side, with the same weights: a position is
      worth for one player the opposite of what it's worth for the other. Pairs weigh more when their empty cells
      are playable now or soon (:data:`NEAR_PAIR_SCORE`).

    Wildcards count toward the color of the other discs of a window. Windows of wildcards only aren't scored.
    """
    owner = owner if owner is not None else owners(palette)
    other = opponent(disc)
    score = 0.0
    threats: dict[int, set[Cell]] = {}

    for window in _windows(board.columns, board.rows):
        window_color = EMPTY
        count = 0
        empty: Cell | None = None
        near = 0.0
        for c, r in window:
            cell = board.at(c, r)
            if cell == EMPTY:
                empty = (c, r)
                below = r - board.height(c)
                near += 1.0 if below == 0 else 0.5 if below == 1 else 0.0
                continue
            count += 1
            if cell == WILDCARD:
                continue
            if window_color == EMPTY:
                window_color = cell
            elif cell != window_color:
                break  # mixed colors: no line possible here
        else:
            if window_color == EMPTY:
                continue  # wildcards only: any color could use them
            if count == 3:
                threats.setdefault(window_color, set()).add(empty)
            elif count == 2:
                pair = PAIR_SCORE + NEAR_PAIR_SCORE * near
                score += pair if owner[window_color] == disc else -pair

    def playable(cells: set[Cell]) -> int:
        return sum(1 for c, r in cells if board.height(c) == r)

    def threats_of(player: int) -> set[Cell]:
        return {cell for c, cells in threats.items() if owner[c] == player for cell in cells}

    if color == WILDCARD:
        if playable(threats_of(disc)):
            return FORCED_WIN_SCORE
    elif owner[color] == disc and playable(threats.get(color, set())):
        return FORCED_WIN_SCORE

    their_draws = (draws or palette)[other]
    def unstoppable(c: int) -> bool:
        if c == WILDCARD:
            cells = threats_of(other)
        elif owner[c] == other:
            cells = threats.get(c, set())
        else:
            return False
        return playable(cells) >= (1 if color in (c, WILDCARD) else 2)

    lost = sum(1 for c in their_draws if unstoppable(c)) / len(their_draws)
    score -= FORCED_WIN_SCORE * lost
    if lost == 1:
        return score

    for threat_color, cells in threats.items():
        score += THREAT_SCORE * len(cells) * (1 if owner[threat_color] == disc else -1)

    for column in _central_columns(board.columns):
        for row in range(board.height(column)):
            cell = board.at(column, row)
            if cell != WILDCARD:
                score += CENTER_SCORE if owner[cell] == disc else -CENTER_SCORE
    return score


class NegamaxStrategy:
    """
    Looks up to **depth** moves ahead, deepening one move at a time. With a **time_budget** (seconds) it stops
    deepening when time is up and plays the result of the deepest completed search; depth 1 always completes.

    Ties between equally good moves are broken at random, so games vary; pass a seeded **rng** for reproducible play.
    """

    def __init__(self, depth: int, rng: random.Random | None = None, time_budget: float | None = None):
        if depth < 1:
            raise ValueError("depth must be at least 1")
        self.depth = depth
        self.time_budget = time_budget
        self._rng = rng or random.Random()
        self.last_depth = 0
        """Depth of the search that decided the last move."""

    @classmethod
    def for_level(
            cls, level: Level, rng: random.Random | None = None, time_budget: float | None = TIME_BUDGET_SECONDS
    ) -> NegamaxStrategy:
        return cls(DEPTHS[level], rng, time_budget)

    def choose(self, position: Position) -> int:
        deadline = time.monotonic() + self.time_budget if self.time_budget is not None else None
        search = _Search(position.board, position.palette, position.draws)
        order = [c for c in _center_first(search.board.columns) if search.board.can_drop(c)]
        if not order:
            raise ValueError("No legal moves")

        max_depth = self.depth
        if any(len(colors) > 1 for colors in search.chances.values()):
            max_depth = max(1, max_depth - CHANCE_DEPTH_PENALTY)

        best: list[int] = []
        for depth in range(1, max_depth + 1):
            search.deadline = deadline if depth > 1 else None
            try:
                best, best_score = self._root(search, position, order, depth)
            except _OutOfTime:
                break
            self.last_depth = depth
            if best_score >= WIN_SCORE:
                break  # a forced win: looking deeper can't improve it
        return self._rng.choice(best)

    @staticmethod
    def _root(search: _Search, position: Position, order: list[int], depth: int) -> tuple[list[int], float]:
        best_score = -math.inf
        best: list[int] = []
        for column in order:
            # window (best - 1, inf): a move scoring exactly the best so far is still exact, so ties are real
            score = search.score_move(column, position.disc, position.color, depth, best_score - 1, math.inf,
                                      known=_known_colors(position))
            if score > best_score:
                best_score, best = score, [column]
            elif score == best_score:
                best.append(column)
        return best, best_score


def _known_colors(position: Position) -> tuple[int, ...]:
    """Colors of the turns after the root move that have already been drawn: the reply, then the player's next."""
    if position.next_colors is None:
        return ()
    return position.next_colors[opponent(position.disc)], position.next_colors[position.disc]


class _Search:
    def __init__(self, board: Board, palette: Palette, draws: Draws | None = None):
        self.board = board
        self.palette = palette
        self.draws = draws or palette
        self.chances = chances(self.draws)
        self.owner = owners(palette)
        self.deadline: float | None = None
        self._nodes = 0

    def score_move(
            self, column: int, disc: int, color: int, depth: int, alpha: float, beta: float,
            known: tuple[int, ...] = (),
    ) -> float:
        """
        Score of dropping **color** in **column** for **disc**, from **disc**'s point of view. **known** are the colors
        of the following turns, in order, as far as they have been drawn.
        """
        self.board.drop(column, color)
        try:
            lines = self.board.winning_lines(column)
            if lines:
                win = WIN_SCORE + depth  # sooner wins score higher
                return win if line_winner(lines, disc, self.owner.__getitem__) == disc else -win
            return -self._turn(opponent(disc), depth - 1, -beta, -alpha, known)
        finally:
            self.board.undo(column)

    def _turn(self, disc: int, depth: int, alpha: float, beta: float, known: tuple[int, ...] = ()) -> float:
        """Value of **disc**'s turn: with its known color, or averaged over the colors it may be given."""
        colors = self.chances[disc]
        if known:
            return self._negamax(disc, known[0], depth, alpha, beta, known[1:])
        if len(colors) == 1:
            return self._negamax(disc, colors[0][0], depth, alpha, beta)
        return sum(p * self._negamax(disc, color, depth, -math.inf, math.inf) for color, p in colors)

    def _negamax(
            self, disc: int, color: int, depth: int, alpha: float, beta: float, known: tuple[int, ...] = (),
    ) -> float:
        self._nodes += 1
        if self.deadline is not None and self._nodes % 256 == 0 and time.monotonic() > self.deadline:
            raise _OutOfTime()
        if self.board.is_full():
            return 0
        if depth == 0:
            return evaluate(self.board, disc, color, self.palette, self.owner, self.draws)

        value = -math.inf
        for column in _center_first(self.board.columns):
            if not self.board.can_drop(column):
                continue
            value = max(value, self.score_move(column, disc, color, depth, alpha, beta, known))
            alpha = max(alpha, value)
            if alpha >= beta:
                break
        return value
