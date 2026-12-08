"""
Real-time session events, delivered through eric-sse channels: one channel per session.

A channel lives while its session can still change. When the game ends, or the session is closed, a last event is
sent and the channel is deleted; each stream then ends after delivering that event, removing its own connection.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from eric_sse.connection import Connection, ConnectionsFactory
from eric_sse.entities import AbstractChannel
from eric_sse.exception import InvalidChannelException, InvalidConnectionException
from eric_sse.listener import MessageQueueListener
from eric_sse.message import Message, MessageContract
from eric_sse.queues import InMemoryQueue
from eric_sse.servers import ChannelContainer

from connect4_api.domain.errors import SessionNotFoundError


class EventType(StrEnum):
    SNAPSHOT = "snapshot"
    """First event of every stream: the state at subscription time."""
    PLAYER_JOINED = "player_joined"
    MOVE = "move"
    SUGGESTION = "suggestion"
    """The AI found a column to suggest to the player to move (ai_suggestion mod)."""
    GAME_OVER = "game_over"
    """Last event when the game ends: the stream ends after it."""
    SESSION_CLOSED = "session_closed"
    """Last event when the session is closed before its game ends: the stream ends after it."""


LAST_EVENTS = frozenset({EventType.GAME_OVER, EventType.SESSION_CLOSED})


@dataclass(frozen=True)
class Event:
    type: EventType
    payload: dict[str, Any]


class EventPublisher(Protocol):
    def open(self, session_id: str) -> None: ...

    def publish(self, session_id: str, event: Event) -> None: ...

    def close(self, session_id: str, last: Event | None = None) -> None:
        """
        No more events for the session: sends **last** (:attr:`EventType.SESSION_CLOSED` by default) to subscribers,
        which ends their streams, and releases the session's resources. Closing twice is harmless.
        """
        ...

    def subscribe(self, session_id: str, first: Callable[[], Event]) -> AsyncIterator[dict]:
        """
        SSE events of a session. **first** is called once the subscription is in place, so no event published
        afterwards can be missed: its result is the first event of the stream. Once the session is closed, the stream
        is that first event only.
        """
        ...


class _SubscriberListener(MessageQueueListener):
    """Stops on the last event of a session: the channel delivers that message, then ends the stream."""

    def on_message(self, msg: MessageContract) -> None:
        if msg.type in LAST_EVENTS:
            self.stop()


class _SubscriberConnections(ConnectionsFactory):
    def create(self, listener: MessageQueueListener | None = None) -> Connection:
        return Connection(listener=listener or _SubscriberListener(), queue=InMemoryQueue())


class SessionChannel(AbstractChannel):
    """Formats messages as sse-starlette events, with JSON data."""

    def __init__(self, channel_id: str):
        super().__init__(channel_id=channel_id, connections_factory=_SubscriberConnections())

    def adapt(self, msg: MessageContract) -> dict:
        return _sse(msg)

    def adapt_error(self, exception: Exception) -> dict:
        return {"event": "error", "data": json.dumps({"error": type(exception).__name__, "message": str(exception)})}


def _sse(msg: MessageContract) -> dict:
    return {"event": msg.type, "data": json.dumps(msg.payload)}


def _message(event: Event) -> Message:
    return Message(msg_type=str(event.type), msg_payload=event.payload)


class EricPublisher:
    """
    Channels are kept in an eric-sse :class:`~eric_sse.servers.ChannelContainer`. Closing a session deletes its
    channel from it; each connection (with its listener and queue) is removed from the channel by its own stream,
    once the last event has been delivered: removing it earlier would cut that event off.
    """

    def __init__(self):
        self._channels = ChannelContainer()

    def open(self, session_id: str) -> None:
        self._channels.register(SessionChannel(channel_id=session_id))

    def publish(self, session_id: str, event: Event) -> None:
        self._channel(session_id).broadcast(_message(event))

    def close(self, session_id: str, last: Event | None = None) -> None:
        try:
            channel = self._channels.get(session_id)
        except InvalidChannelException:
            return
        channel.broadcast(_message(last or Event(EventType.SESSION_CLOSED, {"session_id": session_id})))
        self._channels.rm(session_id)

    def is_open(self, session_id: str) -> bool:
        return session_id in self._channels.get_all_ids()

    def subscriber_count(self, session_id: str) -> int:
        return len(list(self._channel(session_id).get_connections()))

    async def subscribe(self, session_id: str, first: Callable[[], Event]) -> AsyncIterator[dict]:
        try:
            channel = self._channels.get(session_id)
        except InvalidChannelException:
            yield _sse(_message(first()))  # closed: nothing will happen any more
            return
        connection = channel.add_connection()
        try:
            channel.dispatch(connection.id, _message(first()))
            async for item in channel.message_stream(connection.id):
                yield item
        finally:
            try:
                channel.remove_connection(connection.id)
            except InvalidConnectionException:
                pass

    def _channel(self, session_id: str) -> SessionChannel:
        try:
            return self._channels.get(session_id)
        except InvalidChannelException:
            raise SessionNotFoundError(session_id) from None
