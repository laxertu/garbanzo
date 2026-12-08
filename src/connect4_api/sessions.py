from __future__ import annotations

import random
import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from connect4_api.ai import Level, MoveStrategy
from connect4_api.domain.board import Board
from connect4_api.domain.errors import InvalidTokenError, SessionFullError
from connect4_api.domain.game import Game, GameStatus, Move
from connect4_api.domain.mods import Mod

DISCS = (1, 2)


class PlayerKind(StrEnum):
    HUMAN = "human"
    AI = "ai"


class SessionStatus(StrEnum):
    WAITING = "waiting"
    PLAYING = "playing"
    WON = "won"
    DRAW = "draw"


@dataclass(eq=False)
class Player:
    name: str
    disc: int
    kind: PlayerKind
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    token: str | None = field(default=None, repr=False)
    """Secret a human sends to prove who is moving. AI players have none."""
    level: Level | None = None
    strategy: MoveStrategy | None = field(default=None, repr=False)


class Session:
    """A table with two seats and one game. The game starts when both seats are taken."""

    def __init__(
            self,
            name: str,
            created_at: float,
            columns: int = 7,
            rows: int = 6,
            mods: Sequence[Mod] = (),
            rng: random.Random | None = None,
    ):
        self.id = uuid.uuid4().hex
        self.name = name
        self.created_at = created_at
        self.game = Game(Board(columns, rows), mods=mods, rng=rng)
        self.players: dict[int, Player] = {}
        self.suggestion: int | None = None
        """Column the AI suggests to the player to move (ai_suggestion mod), once found. Cleared by every move."""

    @property
    def status(self) -> SessionStatus:
        return {
            GameStatus.NOT_STARTED: SessionStatus.WAITING,
            GameStatus.IN_PROGRESS: SessionStatus.PLAYING,
            GameStatus.WON: SessionStatus.WON,
            GameStatus.DRAW: SessionStatus.DRAW,
        }[self.game.status]

    @property
    def current_player(self) -> Player | None:
        """Whoever has to move, or None when the game isn't running."""
        if self.status is not SessionStatus.PLAYING:
            return None
        return self.players[self.game.current_disc]

    @property
    def winner(self) -> Player | None:
        return self.players.get(self.game.winner) if self.game.winner else None

    def seat_human(self, name: str) -> Player:
        return self._seat(Player(name=name, disc=self._free_disc(), kind=PlayerKind.HUMAN,
                                 token=secrets.token_urlsafe(24)))

    def seat_ai(self, level: Level, strategy: MoveStrategy) -> Player:
        disc = self._free_disc()
        return self._seat(Player(name=f"AI {disc} ({level})", disc=disc, kind=PlayerKind.AI,
                                 level=level, strategy=strategy))

    def player_for_token(self, token: str) -> Player:
        for player in self.players.values():
            if player.token is not None and secrets.compare_digest(player.token, token):
                return player
        raise InvalidTokenError()

    @property
    def mod_names(self) -> list[str]:
        return [mod.name for mod in self.game.mods]

    def play(self, player: Player, column: int) -> Move:
        move = self.game.play(player.disc, column)
        self.suggestion = None
        return move

    def abandon(self, player: Player) -> None:
        """The player gives up: the opponent wins."""
        self.game.abandon(player.disc)

    def _free_disc(self) -> int:
        for disc in DISCS:
            if disc not in self.players:
                return disc
        raise SessionFullError()

    def _seat(self, player: Player) -> Player:
        self.players[player.disc] = player
        if len(self.players) == len(DISCS):
            self.game.start()
        return player
