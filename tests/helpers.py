import random

from garbanzo.domain.board import WILDCARD, Board

SYMBOLS = {".": 0, "X": 1, "O": 2, "*": WILDCARD}


def board_from(picture: str) -> Board:
    """Board from a drawing, top row first: ``.`` empty, ``X`` disc 1, ``O`` disc 2, ``*`` wildcard."""
    rows = [line.split() for line in picture.strip().splitlines()]
    return Board.from_rows([[SYMBOLS[s] for s in row] for row in rows])


class ScriptedRng(random.Random):
    """choice() returns the given values in order, so tests decide the colors drawn."""

    def __init__(self, *values):
        super().__init__(0)
        self.values = list(values)

    def choice(self, seq):
        value = self.values.pop(0)
        assert value in seq
        return value
