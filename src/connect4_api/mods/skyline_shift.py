from connect4_api.domain.game import Game, GameStatus, Move
from connect4_api.domain.mods import Mod


class SkylineShift(Mod):
    """
    Every 4 turns, a random disc from the top of a column (the board's skyline) is moved on top of another random
    column. If it completes four in a row, the owner of its color wins.
    """

    name = "skyline_shift"
    title = "Skyline shift"
    experimental = True
    EVERY = 4
    """A disc moves after every EVERY moves."""

    def on_move(self, game: Game, move: Move) -> None:
        if game.status is not GameStatus.IN_PROGRESS or len(game.moves) % self.EVERY:
            return
        board = game.board
        open_columns = [c for c in range(board.columns) if board.can_drop(c)]
        # A disc can move if another column has room for it
        sources = [c for c in range(board.columns) if board.height(c) and set(open_columns) - {c}]
        if not sources:
            return
        source = game.rng.choice(sources)
        game.shift(source, game.rng.choice([c for c in open_columns if c != source]))
