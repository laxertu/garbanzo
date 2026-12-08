"""
Public representation of sessions. The same shapes are returned by the REST API and carried by SSE events,
so clients parse one format.

Coordinates here are display coordinates: ``row`` 0 is the top row, matching ``board[row][column]``.
"""
from __future__ import annotations

import inspect
from collections import Counter

from pydantic import BaseModel

from garbanzo.ai import Level
from garbanzo.domain.mods import Mod
from garbanzo.sessions import Player, PlayerKind, Session, SessionStatus


class PlayerView(BaseModel):
    id: str
    name: str
    disc: int
    kind: PlayerKind
    colors: list[int]
    """Colors the player owns. One, unless a mod gives more."""
    turn_colors: list[int]
    """Colors the player may be given for a turn, likeliest first: its own, and with some mods the opponent's."""
    next_color: int | None = None
    """Color of the player's next turn (after the current one, for the player to move), drawn in advance.
    Set while the game is running."""
    level: Level | None = None

    @classmethod
    def of(cls, player: Player, session: Session) -> PlayerView:
        game = session.game
        playing = session.status is SessionStatus.PLAYING
        return cls(id=player.id, name=player.name, disc=player.disc, kind=player.kind,
                   colors=list(game.palette[player.disc]),
                   turn_colors=[color for color, _ in Counter(game.draws[player.disc]).most_common()],
                   next_color=game.next_colors[player.disc] if playing else None, level=player.level)


class CellView(BaseModel):
    column: int
    row: int


class AlertView(CellView):
    color: int
    """Color that would complete a line in this cell."""
    playable: bool
    """The cell can be played right now."""


class ShiftView(BaseModel):
    color: int
    source: CellView
    """Where the disc was taken from: the top of its column."""
    target: CellView
    """Where it landed: the top of another column."""


class MoveView(CellView):
    player_id: str
    color: int


class SessionSummary(BaseModel):
    id: str
    name: str
    status: SessionStatus
    players: list[PlayerView]
    mods: list[str]

    @classmethod
    def of(cls, session: Session) -> SessionSummary:
        return cls(id=session.id, name=session.name, status=session.status, players=_players(session),
                   mods=session.mod_names)


class SessionView(SessionSummary):
    columns: int
    rows: int
    board: list[list[int]]
    """Top row first. 0 is empty, -1 a wildcard (wildcard mod: any color), otherwise the color of the disc: see
    players' colors."""
    current_player_id: str | None
    current_color: int | None
    """Color the current player is going to drop."""
    winner_id: str | None
    abandoned_by_id: str | None
    """Set when the game was won because this player gave up."""
    last_move: MoveView | None
    winning_cells: list[CellView]
    last_shift: ShiftView | None
    """A disc a mod moved right after the last move (skyline_shift mod)."""
    alerts: list[AlertView]
    """Cells where the opponent of the player to move could complete a line (threat_alert mod). Empty otherwise."""
    suggestion: int | None
    """Column the AI would play for the human player to move (ai_suggestion mod), once it has found it: it comes
    with a ``suggestion`` event, after the event that started the turn. None otherwise."""

    @classmethod
    def of(cls, session: Session) -> SessionView:
        game = session.game
        board = game.board

        def cell(column: int, row: int) -> dict:
            return {"column": column, "row": board.rows - 1 - row}

        last = game.last_move
        current, winner = session.current_player, session.winner
        shift = game.shifts[-1] if game.shifts and game.shifts[-1].after_moves == len(game.moves) else None
        return cls(
            id=session.id,
            name=session.name,
            status=session.status,
            players=_players(session),
            mods=session.mod_names,
            columns=board.columns,
            rows=board.rows,
            board=board.to_rows(),
            current_player_id=current.id if current else None,
            current_color=game.current_color if current else None,
            winner_id=winner.id if winner else None,
            abandoned_by_id=session.players[game.abandoned_by].id if game.abandoned_by else None,
            last_move=MoveView(**cell(last.column, last.row), player_id=session.players[last.disc].id,
                               color=last.color) if last else None,
            winning_cells=[CellView(**cell(c, r)) for c, r in game.winning_line],
            last_shift=ShiftView(color=shift.color, source=CellView(**cell(shift.from_column, shift.from_row)),
                                 target=CellView(**cell(shift.to_column, shift.to_row))) if shift else None,
            alerts=[AlertView(**cell(a.column, a.row), color=a.color, playable=board.height(a.column) == a.row)
                    for a in game.alerts],
            suggestion=session.suggestion if current else None,
        )


class BoardSizeView(BaseModel):
    columns: int
    rows: int


class ModView(BaseModel):
    name: str
    title: str
    description: str
    suggested_board: BoardSizeView | None
    """Board size the mod plays best on: a default for clients, not enforced."""
    experimental: bool
    """New rules still being tried out."""

    @classmethod
    def of(cls, mod: type[Mod]) -> ModView:
        size = mod.suggested_board
        return cls(
            name=mod.name,
            title=mod.title,
            description=" ".join((inspect.getdoc(mod) or "").split()),
            suggested_board=BoardSizeView(columns=size[0], rows=size[1]) if size else None,
            experimental=mod.experimental,
        )


class JoinedView(BaseModel):
    """Returned once, to the player who joined: the token is the only proof of identity."""
    session_id: str
    player: PlayerView
    token: str


def _players(session: Session) -> list[PlayerView]:
    return [PlayerView.of(p, session) for _, p in sorted(session.players.items())]
