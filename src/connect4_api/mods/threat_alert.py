from connect4_api.domain.game import Alert, Game, opponent
from connect4_api.domain.mods import Mod


class ThreatAlert(Mod):
    """
    Warns the player to move where the opponent could complete four in a row: three discs of one of the opponent's
    colors and a free cell. The rules don't change; handy when random colors make lines hard to follow.
    """

    name = "threat_alert"
    title = "Threat alert"

    def on_turn_start(self, game: Game) -> None:
        other = opponent(game.current_disc)
        game.alerts = sorted(Alert(column, row, color)
                             for (column, row), colors in game.board.completions().items()
                             for color in colors if game.owner(color) == other)

    def on_game_over(self, game: Game) -> None:
        game.alerts = []
