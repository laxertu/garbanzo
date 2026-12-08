from __future__ import annotations

from garbanzo.domain.errors import ColumnFullError, InvalidColumnError

EMPTY = 0
WILDCARD = -1
"""A disc that counts as any color in a line (see the wildcard mod). Real colors are positive."""
CONNECT = 4
MIN_SIZE = CONNECT
MAX_SIZE = 24
"""Mods may enlarge boards beyond what clients can ask for."""

# (column step, row step): horizontal, vertical, both diagonals
DIRECTIONS = ((1, 0), (0, 1), (1, 1), (1, -1))

Position = tuple[int, int]
"""(column, row). Row 0 is the bottom of the board."""


class Board:
    """
    Connect Four grid. Each column is a stack of discs (their colors), so dropping is an append.

    A line is :data:`CONNECT` discs of one color in a row. A :data:`WILDCARD` disc stands for any color, but a line
    needs at least one disc of a real color: that color is the line's.

    Coordinates are (column, row) with row 0 at the bottom: that's where discs fall.
    :meth:`to_rows` gives the grid top row first, as it's displayed.
    """

    def __init__(self, columns: int = 7, rows: int = 6):
        for name, size in (("columns", columns), ("rows", rows)):
            if not MIN_SIZE <= size <= MAX_SIZE:
                raise ValueError(f"{name} must be between {MIN_SIZE} and {MAX_SIZE}")
        self.columns = columns
        self.rows = rows
        self._stacks: list[list[int]] = [[] for _ in range(columns)]
        self._discs = 0

    @classmethod
    def from_rows(cls, rows: list[list[int]]) -> Board:
        """Builds a board from a grid, top row first. Discs must rest on something."""
        board = cls(columns=len(rows[0]), rows=len(rows))
        for row in reversed(rows):
            for column, disc in enumerate(row):
                if disc != EMPTY:
                    board.drop(column, disc)
        if board.to_rows() != rows:
            raise ValueError("Floating discs")
        return board

    def at(self, column: int, row: int) -> int:
        stack = self._stacks[column]
        return stack[row] if row < len(stack) else EMPTY

    def height(self, column: int) -> int:
        """Discs in **column**: the row the next one lands on."""
        return len(self._stacks[column])

    def can_drop(self, column: int) -> bool:
        return 0 <= column < self.columns and len(self._stacks[column]) < self.rows

    def legal_moves(self) -> list[int]:
        return [c for c in range(self.columns) if len(self._stacks[c]) < self.rows]

    def is_full(self) -> bool:
        return self._discs == self.columns * self.rows

    @property
    def disc_count(self) -> int:
        return self._discs

    def drop(self, column: int, disc: int) -> int:
        """Drops a disc and returns the row it landed on."""
        if not 0 <= column < self.columns:
            raise InvalidColumnError(column)
        stack = self._stacks[column]
        if len(stack) >= self.rows:
            raise ColumnFullError(column)
        stack.append(disc)
        self._discs += 1
        return len(stack) - 1

    def undo(self, column: int) -> None:
        """Removes the top disc of a column. Used by the AI to explore moves in place."""
        self._stacks[column].pop()
        self._discs -= 1

    def connects(self, column: int) -> bool:
        """True if the top disc of **column** is part of a line of :data:`CONNECT`."""
        return bool(self.winning_lines(column))

    def winning_lines(self, column: int) -> dict[int, list[Position]]:
        """
        Lines of at least :data:`CONNECT` through the top disc of **column**, by color. A disc of a real color is in
        lines of its color only, so there's at most one. A wildcard may complete lines of several colors at once.
        """
        row = len(self._stacks[column]) - 1
        if row < 0:
            return {}
        disc = self._stacks[column][row]
        lines = {}
        for color in (disc,) if disc != WILDCARD else self._colors_beyond_wildcards(column, row):
            for dc, dr in DIRECTIONS:
                line = [(column, row)]
                colored = disc == color
                for sign in (1, -1):
                    c, r = column + sign * dc, row + sign * dr
                    while 0 <= c < self.columns and 0 <= r < self.rows:
                        cell = self.at(c, r)
                        if cell != color and cell != WILDCARD:
                            break
                        colored = colored or cell == color
                        line.append((c, r))
                        c, r = c + sign * dc, r + sign * dr
                if len(line) >= CONNECT and colored:
                    lines[color] = sorted(line)
                    break
        return lines

    def _colors_beyond_wildcards(self, column: int, row: int) -> list[int]:
        """The colors a wildcard at (column, row) may join: the first real color in each direction, past wildcards."""
        colors = set()
        for dc, dr in DIRECTIONS:
            for sign in (1, -1):
                c, r = column + sign * dc, row + sign * dr
                while 0 <= c < self.columns and 0 <= r < self.rows and self.at(c, r) == WILDCARD:
                    c, r = c + sign * dc, r + sign * dr
                if 0 <= c < self.columns and 0 <= r < self.rows and self.at(c, r) != EMPTY:
                    colors.add(self.at(c, r))
        return sorted(colors)

    def completions(self) -> dict[Position, set[int]]:
        """
        Empty cells that would complete a line of :data:`CONNECT`, with the color(s) that would: every run of
        CONNECT cells holding CONNECT - 1 discs of one color and one empty cell, at an end or in a gap. Wildcards in
        the run count as that color. Runs of wildcards only are left out: any color would complete them.
        """
        result: dict[Position, set[int]] = {}
        for c in range(self.columns):
            for r in range(self.rows):
                for dc, dr in DIRECTIONS:
                    cells = [(c + dc * i, r + dr * i) for i in range(CONNECT)]
                    if not all(0 <= x < self.columns and 0 <= y < self.rows for x, y in cells):
                        continue
                    discs = [self.at(x, y) for x, y in cells]
                    colors = set(discs) - {EMPTY, WILDCARD}
                    if discs.count(EMPTY) == 1 and len(colors) == 1:
                        result.setdefault(cells[discs.index(EMPTY)], set()).update(colors)
        return result

    def copy(self) -> Board:
        clone = Board.__new__(Board)
        clone.columns = self.columns
        clone.rows = self.rows
        clone._stacks = [list(s) for s in self._stacks]
        clone._discs = self._discs
        return clone

    def to_rows(self) -> list[list[int]]:
        """The grid, top row first."""
        return [[self.at(c, r) for c in range(self.columns)] for r in reversed(range(self.rows))]

    def __str__(self) -> str:
        symbols = {EMPTY: ".", WILDCARD: "*", 1: "X", 2: "O"}
        return "\n".join(" ".join(symbols[d] for d in row) for row in self.to_rows())
