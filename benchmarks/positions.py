"""
Benchmark positions for the AI, by game mode.

Each position is drawn bottom rows only, top row first: ``.`` is empty, a digit is a disc of that color. Columns are
named ``a``, ``b``, … from the left. The palette and the color draws come from the mods, as in a real game.

``intended`` names the move(s) the theme is about. The runner doesn't trust it: an oracle that only counts wins and
losses (see ``ai_benchmark.oracle``) decides which moves are good, and the runner refuses a position whose intended
moves aren't among them, or where every move is equally good.

Some mistakes only cost later than any search sees, e.g. a forced disc that extends the opponent's lines: the oracle
rates every safe move the same. Those positions are judged by a **principle** instead: the good moves are exactly
the intended ones, which must still be among the oracle's best.
"""
from dataclasses import dataclass, field

CLASSIC: tuple[str, ...] = ()
DUAL = ("dual_colors",)
OPPONENT = ("opponent_colors",)
BOTH = ("dual_colors", "opponent_colors")

MODES = {"classic": CLASSIC, "dual": DUAL, "opponent": OPPONENT, "both": BOTH}


@dataclass(frozen=True)
class Case:
    name: str
    mode: str
    drawing: str
    disc: int
    """Player to move."""
    color: int
    """Color it drops this turn."""
    intended: str
    """Column letters of the move(s) the theme is about."""
    theme: str
    next_colors: dict[int, int] | None = field(default=None)
    """Colors already announced for each player's next turn, as the game shows them. None: not drawn yet."""
    columns: int = 7
    rows: int = 6
    principle: bool = False
    """Judged by the theme, not the oracle: good moves are the intended ones."""


CASES = [
    # Classic

    Case("take the win", "classic", """
        2 . . . . . .
        1 1 1 . 2 2 .
    """, disc=1, color=1, intended="d", theme="complete four now"),
    Case("block the win", "classic", """
        . . . . . 1 .
        2 2 2 . . 1 1
    """, disc=1, color=1, intended="d", theme="stop the opponent's four"),
    Case("stop the open three", "classic", """
        . . . . . . 1
        . . 2 2 . . 1
    """, disc=1, color=1, intended="be", theme="two in a row with both ends open becomes unstoppable: take an end"),
    Case("don't play under their threat", "classic", """
        2 2 2 . . . 1
        1 2 1 . . . 1
    """, disc=1, color=1, intended="abcefg", theme="d1 lets the opponent drop on d2"),
    Case("make a double threat", "classic", """
        . . . . . . 2
        . 1 1 . . . 2
    """, disc=1, color=1, intended="d", theme="b, c, d with both ends open: the opponent can block only one"),

    # Dual colors: 1 and 3 for player 1, 2 and 4 for player 2

    Case("win with the color in hand", "dual", """
        . . . . . 3 .
        2 4 . . . 3 2
        1 1 1 . 4 3 2
    """, disc=1, color=3, intended="f", theme="holding purple, only the purple line wins: a, b, c are red"),
    Case("block the color they will draw", "dual", """
        . . . . . . 4
        1 3 . . 3 1 4
        2 2 2 . 1 3 4
    """, disc=1, color=1, next_colors={1: 1, 2: 4}, intended="g",
         theme="the opponent's next color is green: block the green four, the yellow one can wait"),
    Case("block the other color they will draw", "dual", """
        . . . . . . 4
        1 3 . . 3 1 4
        2 2 2 . 1 3 4
    """, disc=1, color=1, next_colors={1: 1, 2: 2}, intended="d",
         theme="same board, but the opponent's next color is yellow"),

    # Opponent's colors: classic palette, about one turn in four in the opponent's color

    Case("forced: don't complete their line", "opponent", """
        . . . . . . 1
        2 2 2 . . 1 1
    """, disc=1, color=2, intended="abcefg", theme="forced to drop yellow: yellow on d completes the opponent's four"),
    Case("own color: block their line", "opponent", """
        . . . . . . 1
        2 2 2 . . 1 1
    """, disc=1, color=1, intended="d", theme="same board, holding red: block d"),
    Case("they are forced next: any three wins", "opponent", """
        2 . 1 1 . 2 .
    """, disc=1, color=1, next_colors={1: 1, 2: 1}, intended="be",
         theme="the opponent must drop red next: a red three with one open end can't be blocked"),
    Case("you are forced next: stop their three now", "opponent", """
        . . . . . . 2
        . . . 1 1 2 1
    """, disc=2, color=2, next_colors={1: 1, 2: 1}, intended="bc",
         theme="our next disc is red: if red gets c, its open end b can't be blocked by us"),
    Case("forced next, tempted by a column three", "opponent", """
        . . . . . . 2
        . . . . . 1 2
        . . . 1 1 2 1
    """, disc=2, color=2, next_colors={1: 1, 2: 1}, intended="bc",
         theme="as above, but a yellow three in g is tempting: only a lookahead that knows a forced color can't block"
               " sees the red three coming"),
    Case("forced next, tempted by a row three", "opponent", """
        . . . . . 1 .
        . . . . . 2 2
        . . . 1 1 2 1
    """, disc=2, color=2, next_colors={1: 1, 2: 1}, intended="bc",
         theme="as above, the temptation is e2, a yellow three on row 2"),

    # Both mods

    Case("forced green: don't complete their line", "both", """
        . . . . . . 3
        4 4 4 . . 1 3
    """, disc=1, color=4, intended="abcefg", theme="forced to drop green: green on d completes the opponent's four"),
    Case("they are forced to purple: purple three wins", "both", """
        2 . 3 3 . 4 .
    """, disc=1, color=3, next_colors={1: 3, 2: 3}, intended="be",
         theme="the opponent must drop purple next: a purple three with one open end can't be blocked"),
    Case("you are forced to purple next: stop it now", "both", """
        . . . . . . 4
        . . . 3 3 2 1
    """, disc=2, color=2, next_colors={1: 3, 2: 3}, intended="bc",
         theme="our next disc is purple: if purple gets c, its open end b can't be blocked by us"),
    Case("forced to purple next, tempted by green", "both", """
        . . . . . 1 .
        . . . . . 4 4
        . . . 3 3 4 1
    """, disc=2, color=4, next_colors={1: 3, 2: 3}, intended="bc",
         theme="as above, with green discs to build on elsewhere"),
    Case("forced red: don't extend their lines", "both", """
        . . . . . . 1 1 . . . . . . .
        . . . . . . 3 2 1 . . . . . .
        . . . . . 2 1 1 2 . . . . . .
    """, disc=2, color=1, next_colors={1: 1, 2: 4}, intended="abcdklmno", columns=15, rows=12, principle=True,
         theme="forced to drop red, put it where it touches no red line: f2, e1, h4 or i3 give red pairs or a three,"
               " g and j lose at once (from a real game)"),
]
