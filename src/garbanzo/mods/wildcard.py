from garbanzo.domain.board import WILDCARD
from garbanzo.domain.game import Game
from garbanzo.domain.mods import Mod


class Wildcard(Mod):
    """
    About one turn in eight, a player gets a wildcard instead of their color. A wildcard counts as any color of any
    player: it completes their own four, but dropped where the opponent needs one disc, it completes theirs. If it
    completes lines of both players, the one who dropped it wins.
    """

    name = "wildcard"
    title = "Wildcard"
    experimental = True
    CHANCE = 8
    """One turn in CHANCE gives a wildcard."""

    def on_game_start(self, game: Game) -> None:
        # The colors a player may be given keep their share of (CHANCE - 1) / CHANCE, the wildcard gets 1 / CHANCE
        game.draws = {disc: colors * (self.CHANCE - 1) + (WILDCARD,) * len(colors)
                      for disc, colors in game.draws.items()}
