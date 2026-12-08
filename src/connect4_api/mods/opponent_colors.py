from connect4_api.domain.game import Game, opponent
from connect4_api.domain.mods import Mod


class OpponentColors(Mod):
    """
    About one turn in four, a player has to drop one of the opponent's colors. Four in a row win for the owner of
    their color, whoever dropped them: a forced color may hand the opponent the game.
    """

    name = "opponent_colors"
    title = "Opponent's colors"
    suggested_board = (15, 12)
    experimental = True
    CHANCE = 4
    """One turn in CHANCE gives the opponent's color."""

    def on_game_start(self, game: Game) -> None:
        # Own colors keep their share of (CHANCE - 1) / CHANCE, the opponent's get 1 / CHANCE, as repeated entries
        draws = {}
        for disc, own in game.draws.items():
            theirs = game.palette[opponent(disc)]
            draws[disc] = own * ((self.CHANCE - 1) * len(theirs)) + theirs * len(own)
        game.draws = draws
