from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Sequence

from connect4_api.ai import Level, MoveStrategy, NegamaxStrategy
from connect4_api.domain.errors import SessionNotFoundError, TooManySessionsError
from connect4_api.events import Event, EventPublisher, EventType
from connect4_api.mods import AiSuggestion, create_mods
from connect4_api.sessions import Player, PlayerKind, Session, SessionStatus
from connect4_api.settings import Settings
from connect4_api.views import SessionView

logger = logging.getLogger(__name__)

StrategyFactory = Callable[[Level], MoveStrategy]


class GameService:
    """
    Use cases. Keeps sessions in memory and publishes an event for every change.

    AI players move in background tasks: their search runs in a worker thread, on a copy of the board, so it
    never blocks the event loop. Every state change happens on the event loop, so no locking is needed. Suggestions
    (ai_suggestion mod) are searched for the same way.
    """

    def __init__(
            self,
            settings: Settings,
            publisher: EventPublisher,
            clock: Callable[[], float] = time.monotonic,
            strategy_factory: StrategyFactory = NegamaxStrategy.for_level,
    ):
        self._settings = settings
        self._publisher = publisher
        self._clock = clock
        self._strategy_factory = strategy_factory
        self._sessions: dict[str, Session] = {}
        self._ai_tasks: dict[str, asyncio.Task] = {}
        self._suggestion_tasks: dict[str, asyncio.Task] = {}

    # Queries

    def get(self, session_id: str) -> Session:
        try:
            return self._sessions[session_id]
        except KeyError:
            raise SessionNotFoundError(session_id) from None

    def list(self, status: SessionStatus | None = None) -> list[Session]:
        self._remove_expired()
        sessions = sorted(self._sessions.values(), key=lambda s: s.created_at, reverse=True)
        return [s for s in sessions if status is None or s.status is status]

    # Commands

    def create(self, name: str, columns: int = 7, rows: int = 6, mods: Sequence[str] | None = None) -> Session:
        """**mods** defaults to the configured default mods; pass an empty list for a classic game."""
        if mods is None:
            mods = self._settings.default_mods
        self._remove_expired()
        if len(self._sessions) >= self._settings.max_sessions:
            raise TooManySessionsError(self._settings.max_sessions)
        session = Session(name=name, created_at=self._clock(), columns=columns, rows=rows, mods=create_mods(mods))
        self._sessions[session.id] = session
        self._publisher.open(session.id)
        return session

    def join(self, session_id: str, name: str) -> Player:
        session = self.get(session_id)
        player = session.seat_human(name)
        self._after_join(session)
        return player

    def add_ai(self, session_id: str, level: Level) -> Player:
        session = self.get(session_id)
        player = session.seat_ai(level, self._strategy_factory(level))
        self._after_join(session)
        return player

    def move(self, session_id: str, token: str, column: int) -> Session:
        session = self.get(session_id)
        player = session.player_for_token(token)
        self._play(session, player, column)
        return session

    def abandon(self, session_id: str, token: str) -> Session:
        """
        The player gives up and the opponent wins. While waiting for an opponent, the player is alone at the table:
        the session is closed.
        """
        session = self.get(session_id)
        player = session.player_for_token(token)
        if session.status is SessionStatus.WAITING:
            self._remove(session.id)
        else:
            session.abandon(player)
            self._game_over(session)
        return session

    def delete(self, session_id: str) -> None:
        self.get(session_id)
        self._remove(session_id)

    async def wait_for_ai(self, session_id: str) -> None:
        """Returns when the AI has no pending moves in the session."""
        task = self._ai_tasks.get(session_id)
        if task is not None:
            await task

    async def wait_for_suggestion(self, session_id: str) -> None:
        """Returns when no suggestion is being searched for in the session."""
        task = self._suggestion_tasks.get(session_id)
        if task is not None:
            await task

    async def shutdown(self) -> None:
        for session_id in list(self._sessions):
            self._remove(session_id)

    # Internals

    def _after_join(self, session: Session) -> None:
        self._publish(session, EventType.PLAYER_JOINED)
        self._schedule_ai(session)
        self._schedule_suggestion(session)

    def _play(self, session: Session, player: Player, column: int) -> None:
        self._apply(session, player, column)
        self._schedule_ai(session)

    def _apply(self, session: Session, player: Player, column: int) -> None:
        session.play(player, column)
        self._publish(session, EventType.MOVE)
        if session.status in (SessionStatus.WON, SessionStatus.DRAW):
            self._game_over(session)
        else:
            self._schedule_suggestion(session)

    def _publish(self, session: Session, event_type: EventType) -> None:
        self._publisher.publish(session.id, self._event(session, event_type))

    def _game_over(self, session: Session) -> None:
        """Nothing can happen any more: GAME_OVER is the last event, and the event channel is released."""
        self._publisher.close(session.id, self._event(session, EventType.GAME_OVER))

    @staticmethod
    def _event(session: Session, event_type: EventType) -> Event:
        return Event(event_type, SessionView.of(session).model_dump(mode="json"))

    def _schedule_ai(self, session: Session) -> None:
        current = session.current_player
        if current is None or current.kind is not PlayerKind.AI:
            return
        running = self._ai_tasks.get(session.id)
        if running is not None and not running.done():
            return
        self._start_task(self._ai_tasks, session.id, self._run_ai(session))

    def _schedule_suggestion(self, session: Session) -> None:
        """With the ai_suggestion mod, searches the column to suggest to the human player to move."""
        current = session.current_player
        if current is None or current.kind is not PlayerKind.HUMAN or AiSuggestion.name not in session.mod_names:
            return
        running = self._suggestion_tasks.get(session.id)
        if running is not None:
            running.cancel()  # for a previous turn: its search thread runs on, but its result is dropped
        self._start_task(self._suggestion_tasks, session.id, self._suggest(session, len(session.game.moves)))

    def _start_task(self, tasks: dict[str, asyncio.Task], session_id: str, coroutine) -> None:
        task = asyncio.get_running_loop().create_task(coroutine)
        tasks[session_id] = task
        task.add_done_callback(lambda t: self._forget_task(tasks, session_id, t))

    @staticmethod
    def _forget_task(tasks: dict[str, asyncio.Task], session_id: str, task: asyncio.Task) -> None:
        if tasks.get(session_id) is task:
            del tasks[session_id]

    async def _run_ai(self, session: Session) -> None:
        """Plays AI moves until it's a human's turn or the game is over: in an AI battle, the whole game."""
        try:
            while (player := session.current_player) is not None and player.kind is PlayerKind.AI:
                if self._settings.ai_move_delay_seconds > 0:
                    await asyncio.sleep(self._settings.ai_move_delay_seconds)
                column = await asyncio.to_thread(player.strategy.choose, session.game.position())
                if session.id not in self._sessions or session.current_player is not player:
                    return  # closed or abandoned meanwhile
                self._apply(session, player, column)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("AI failed to move in session %s", session.id)

    async def _suggest(self, session: Session, turn: int) -> None:
        """Publishes the column the AI would play, if it is still the same turn (**turn** moves played) once found."""
        try:
            strategy = self._strategy_factory(AiSuggestion.level)
            column = await asyncio.to_thread(strategy.choose, session.game.position())
            if (session.id not in self._sessions or session.status is not SessionStatus.PLAYING
                    or len(session.game.moves) != turn):
                return  # closed, over or moved on meanwhile
            session.suggestion = column
            self._publish(session, EventType.SUGGESTION)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("AI failed to suggest a move in session %s", session.id)

    def _remove(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        for tasks in (self._ai_tasks, self._suggestion_tasks):
            task = tasks.pop(session_id, None)
            if task is not None:
                task.cancel()
        self._publisher.close(session_id)

    def _remove_expired(self) -> None:
        deadline = self._clock() - self._settings.session_ttl_seconds
        for session in [s for s in self._sessions.values() if s.created_at <= deadline]:
            logger.info("Session %s expired", session.id)
            self._remove(session.id)
