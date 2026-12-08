"""
Scores the AI on the positions of ``positions.py``: for each one, the share of picks that are good moves.

Good moves are decided by an oracle that knows nothing of the AI's evaluation: a full expectimax search that only
counts wins (+1) and losses (-1), averaged over the colors a player may be given, as the game draws them. A position
is kept only if the oracle agrees with its intended moves and doesn't rate every move the same.

    uv run python benchmarks/ai_benchmark.py                       # easy, medium, hard as played
    uv run python benchmarks/ai_benchmark.py --depth 1 2 3 4       # fixed depths, no time budget
    uv run python benchmarks/ai_benchmark.py --ai path/to/ai.py    # another version of the AI

``--depth`` is the AI's own depth: with random colors (any mod) it searches ``ai.CHANCE_DEPTH_PENALTY`` (2) moves
less, so depths 1 to 3 all look one move ahead there.
"""
from __future__ import annotations

import argparse
import importlib.util
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from positions import CASES, MODES, Case  # noqa: E402

from garbanzo import ai as default_ai  # noqa: E402
from garbanzo.domain.board import Board  # noqa: E402
from garbanzo.domain.game import Game, Position, line_winner, opponent  # noqa: E402
from garbanzo.mods import create_mods  # noqa: E402

ORACLE_DEPTH = 4
"""Plies the oracle looks ahead: enough for every theme (a threat made, not blocked, completed)."""
SEEDS = 5
"""Picks per position: the AI breaks ties at random."""


def column(letter: str) -> int:
    return ord(letter) - ord("a")


def letters(columns) -> str:
    return "".join(sorted(chr(ord("a") + c) for c in columns))


def board_of(case: Case) -> Board:
    drawn = [line.split() for line in case.drawing.strip().splitlines()]
    rows = [[0] * case.columns for _ in range(case.rows - len(drawn))]
    rows += [[0 if s == "." else int(s) for s in line] for line in drawn]
    return Board.from_rows(rows)


def rules(case: Case) -> tuple[dict, dict]:
    """Palette and draws of the case's mode, as a real game sets them."""
    game = Game(Board(case.columns, case.rows), create_mods(MODES[case.mode]), random.Random(0))
    game.start()
    return dict(game.palette), dict(game.draws)


def position(case: Case) -> Position:
    palette, draws = rules(case)
    return Position(board_of(case), case.disc, case.color, palette, case.next_colors, draws)


def oracle(case: Case, depth: int = ORACLE_DEPTH) -> dict[int, float]:
    """Expected result of each move for the player to move: +1 win, -1 loss, 0 nothing decided within **depth**."""
    palette, draws = rules(case)
    owner = {color: disc for disc, colors in palette.items() for color in colors}
    chances = {disc: [(c, n / len(colors)) for c, n in Counter(colors).items()] for disc, colors in draws.items()}
    board = board_of(case)

    def move(col: int, disc: int, color: int, depth: int, known: tuple[int, ...]) -> float:
        board.drop(col, color)
        try:
            lines = board.winning_lines(col)
            if lines:
                return 1.0 if line_winner(lines, disc, owner.__getitem__) == disc else -1.0
            if depth == 1 or board.is_full():
                return 0.0
            return -turn(opponent(disc), depth - 1, known)
        finally:
            board.undo(col)

    def turn(disc: int, depth: int, known: tuple[int, ...]) -> float:
        colors, rest = ([(known[0], 1.0)], known[1:]) if known else (chances[disc], ())
        legal = [c for c in range(board.columns) if board.can_drop(c)]
        return sum(p * max(move(c, disc, color, depth, rest) for c in legal) for color, p in colors)

    nc = case.next_colors
    known = (nc[opponent(case.disc)], nc[case.disc]) if nc else ()
    return {c: move(c, case.disc, case.color, depth, known) for c in range(board.columns) if board.can_drop(c)}


def good_moves(case: Case) -> set[int]:
    values = oracle(case)
    best = max(values.values())
    good = {c for c, v in values.items() if v >= best - 1e-9}
    if case.principle:
        intended = {column(x) for x in case.intended}
        if not intended <= good:
            raise ValueError(f"{case.name}: the principle asks for {case.intended}, but the oracle's good moves are"
                             f" {letters(good)}")
        return intended
    if len(good) == len(values):
        raise ValueError(f"{case.name}: every move is as good, the position tests nothing")
    if not {column(x) for x in case.intended} <= good:
        raise ValueError(f"{case.name}: intended {case.intended}, but the oracle's good moves are {letters(good)}"
                         f" ({ {letters([c]): round(v, 2) for c, v in values.items()} })")
    return good


def load(path: str):
    spec = importlib.util.spec_from_file_location("ai_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--depth", type=int, nargs="+", help="fixed search depths instead of the levels (2 less with random colors)")
    parser.add_argument("--ai", help="path of another ai.py to benchmark")
    args = parser.parse_args()
    ai = load(args.ai) if args.ai else default_ai

    if args.depth:
        configs = {f"depth {d}": (lambda d: lambda rng: ai.NegamaxStrategy(d, rng, time_budget=None))(d)
                   for d in args.depth}
    else:
        configs = {level.value: (lambda level: lambda rng: ai.NegamaxStrategy.for_level(level, rng))(level)
                   for level in ai.Level}

    header = f"{'mode':9} {'position':46} {'good':7}" + "".join(f"{name:>9}" for name in configs)
    print(header + "\n" + "-" * len(header))
    totals: dict[tuple[str, str], list[int]] = {}
    for case in CASES:
        good = good_moves(case)
        row = f"{case.mode:9} {case.name + (' *' if case.principle else ''):46} {letters(good)[:7]:7}"
        for name, make in configs.items():
            hits = sum(make(random.Random(seed)).choose(position(case)) in good for seed in range(SEEDS))
            total = totals.setdefault((case.mode, name), [0, 0])
            total[0] += hits
            total[1] += SEEDS
            row += f"{f'{hits}/{SEEDS}':>9}"
        print(row)

    print("\n* judged by a principle, not by the oracle (see positions.py)")
    print("\n" + f"{'mode':9}" + "".join(f"{name:>9}" for name in configs))
    for mode in MODES:
        cells = [totals.get((mode, name)) for name in configs]
        if cells[0]:
            print(f"{mode:9}" + "".join(f"{round(100 * h / n):>8}%" for h, n in cells))


if __name__ == "__main__":
    main()
