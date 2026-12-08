from connect4_api.domain.game import Game
from connect4_api.domain.mods import Mod


class DualColors(Mod):
    """
    Every player owns two colors. Each player's color is drawn at random one turn ahead, so players always know
    which color they will have to play next. Four in a row must be of the same color.
    """

    name = "dual_colors"
    title = "Dual colors"
    PALETTE = {1: (1, 3), 2: (2, 4)}
    suggested_board = (10, 9)

    def on_attach(self, game: Game) -> None:
        game.palette = self.PALETTE  # the game then draws each turn's color among the player's own
