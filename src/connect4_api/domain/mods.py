"""
Mods change the rules by reacting to game events. A mod overrides the hooks it needs; each one receives the game,
which it may change: e.g. its palette, or the color the current player is going to drop.

Hooks run in the order mods were given to the game.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

if TYPE_CHECKING:
    from connect4_api.domain.game import Game, Move


class Mod:
    name: ClassVar[str]
    """Identifier clients use to pick the mod."""
    title: ClassVar[str]
    """Human readable name. The docstring of the mod class describes it to players."""
    suggested_board: ClassVar[tuple[int, int] | None] = None
    """(columns, rows) the mod plays best on. Clients may offer it as the default size; it isn't enforced."""
    experimental: ClassVar[bool] = False
    """New rules still being tried out: clients label the mod so."""

    def on_attach(self, game: Game) -> None:
        """The game has been created. Configure it here, e.g. set its palette or replace its (empty) board."""

    def on_game_start(self, game: Game) -> None:
        """
        Both players are seated, before the first turn starts. Every mod has configured the game: change
        ``game.draws`` (how turn colors are drawn, from the palette by default) here, so mods combine in any order.
        The game then draws the colors of the first turns.
        """

    def on_turn_start(self, game: Game) -> None:
        """
        A turn begins for ``game.current_disc``, with ``game.current_color``, announced in advance. The color of
        the player's following turn has just been drawn into ``game.next_colors``. Mods may change either; colors
        must be among the player's ``game.draws``.
        """

    def on_move(self, game: Game, move: Move) -> None:
        """
        A disc has been dropped, and the game status updated. While the game goes on, mods may move discs here (see
        ``Game.shift``), which may end it.
        """

    def on_game_over(self, game: Game) -> None:
        """The game has been won, drawn or abandoned (see ``game.abandoned_by``)."""
