from __future__ import annotations

from garbanzo.domain.errors import ColumnFullError, InvalidColumnError

EMPTY = 0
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
    Four-in-a-row grid. Each column is a stack of discs (1 or 2), so dropping is an append.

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
        return self.winning_line(column) is not None

    def winning_line(self, column: int) -> list[Position] | None:
        """The line through the top disc of **column**, if it's at least :data:`CONNECT` long."""
        row = len(self._stacks[column]) - 1
        if row < 0:
            return None
        disc = self._stacks[column][row]
        for dc, dr in DIRECTIONS:
            line = [(column, row)]
            for sign in (1, -1):
                c, r = column + sign * dc, row + sign * dr
                while 0 <= c < self.columns and 0 <= r < self.rows and self.at(c, r) == disc:
                    line.append((c, r))
                    c, r = c + sign * dc, r + sign * dr
            if len(line) >= CONNECT:
                return sorted(line)
        return None

    def completions(self) -> dict[Position, set[int]]:
        """
        Empty cells that would complete a line of :data:`CONNECT`, with the color(s) that would: every run of
        CONNECT cells holding CONNECT - 1 discs of one color and one empty cell, at an end or in a gap.
        """
        result: dict[Position, set[int]] = {}
        for c in range(self.columns):
            for r in range(self.rows):
                for dc, dr in DIRECTIONS:
                    cells = [(c + dc * i, r + dr * i) for i in range(CONNECT)]
                    if not all(0 <= x < self.columns and 0 <= y < self.rows for x, y in cells):
                        continue
                    discs = [self.at(x, y) for x, y in cells]
                    colors = set(discs) - {EMPTY}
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
        symbols = {EMPTY: ".", 1: "X", 2: "O"}
        return "\n".join(" ".join(symbols[d] for d in row) for row in self.to_rows())
