import threading

import anyio
import pytest

from connect4_api.ai import Level
from connect4_api.domain.errors import (GameOverError, InvalidTokenError, NotYourTurnError, SessionNotFoundError,
                                        TooManySessionsError)
from connect4_api.events import Event, EventType
from connect4_api.service import GameService
from connect4_api.sessions import PlayerKind, SessionStatus
from connect4_api.settings import Settings

pytestmark = pytest.mark.anyio


class FakePublisher:
    def __init__(self):
        self.open_sessions: set[str] = set()
        self.events: list[tuple[str, Event]] = []
        self.closed: list[str] = []

    def open(self, session_id):
        self.open_sessions.add(session_id)

    def publish(self, session_id, event):
        assert session_id in self.open_sessions
        self.events.append((session_id, event))

    def close(self, session_id, last=None):
        if session_id not in self.open_sessions:
            return
        if last is not None:
            self.events.append((session_id, last))
        self.open_sessions.discard(session_id)
        self.closed.append(session_id)

    def subscribe(self, session_id, first):
        raise NotImplementedError

    def types(self) -> list[EventType]:
        return [e.type for _, e in self.events]


class ColumnStrategy:
    """Plays the first legal column from a preferred order."""

    def __init__(self, *columns):
        self.columns = columns

    def choose(self, position):
        return next(c for c in self.columns if position.board.can_drop(c))


class FailingStrategy:
    def choose(self, position):
        raise RuntimeError("boom")


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def publisher():
    return FakePublisher()


@pytest.fixture
def clock():
    return Clock()


def make_service(publisher, clock=None, strategy=None, **settings) -> GameService:
    settings.setdefault("ai_move_delay_seconds", 0)
    settings.setdefault("default_mods", [])
    return GameService(
        Settings(**settings),
        publisher,
        clock=clock or Clock(),
        strategy_factory=lambda level: strategy or ColumnStrategy(6, 5, 4, 3, 2, 1, 0),
    )


async def test_human_vs_human(publisher):
    service = make_service(publisher)
    session = service.create("game")
    alice = service.join(session.id, "alice")
    bob = service.join(session.id, "bob")

    for token, column in [(alice.token, 0), (bob.token, 6), (alice.token, 1), (bob.token, 6),
                          (alice.token, 2), (bob.token, 6), (alice.token, 3)]:
        service.move(session.id, token, column)

    assert session.status is SessionStatus.WON
    assert session.winner is alice
    assert publisher.types() == [EventType.PLAYER_JOINED] * 2 + [EventType.MOVE] * 7 + [EventType.GAME_OVER]
    assert publisher.events[-1][1].payload["winner_id"] == alice.id
    assert publisher.closed == [session.id]  # game over: the event channel is released, the session is kept
    assert service.get(session.id) is session


async def test_token_decides_who_moves(publisher):
    service = make_service(publisher)
    session = service.create("game")
    service.join(session.id, "alice")
    bob = service.join(session.id, "bob")
    with pytest.raises(NotYourTurnError):
        service.move(session.id, bob.token, 0)
    with pytest.raises(InvalidTokenError):
        service.move(session.id, "forged", 0)


async def test_ai_replies_to_human(publisher):
    service = make_service(publisher)
    session = service.create("game")
    alice = service.join(session.id, "alice")
    service.add_ai(session.id, Level.EASY)
    await service.wait_for_ai(session.id)
    assert len(session.game.moves) == 0, "the human moves first"

    service.move(session.id, alice.token, 0)
    await service.wait_for_ai(session.id)

    assert session.game.board.at(6, 0) == 2
    assert session.current_player is alice


async def test_ai_moves_first_when_seated_first(publisher):
    service = make_service(publisher)
    session = service.create("game")
    service.add_ai(session.id, Level.EASY)
    alice = service.join(session.id, "alice")
    await service.wait_for_ai(session.id)
    assert session.game.board.at(6, 0) == 1
    assert session.current_player is alice


async def test_ai_battle_plays_to_the_end(publisher):
    service = make_service(publisher)
    session = service.create("battle")
    service.add_ai(session.id, Level.EASY)
    service.add_ai(session.id, Level.EASY)
    await service.wait_for_ai(session.id)
    assert session.status in (SessionStatus.WON, SessionStatus.DRAW)
    assert publisher.types()[-1] is EventType.GAME_OVER


async def test_ai_error_does_not_crash_the_service(publisher):
    service = make_service(publisher, strategy=FailingStrategy())
    session = service.create("game")
    service.add_ai(session.id, Level.EASY)
    service.join(session.id, "alice")
    await service.wait_for_ai(session.id)
    assert session.status is SessionStatus.PLAYING
    assert session.game.moves == []


async def test_delete_stops_the_ai_and_closes_the_stream(publisher):
    service = make_service(publisher, ai_move_delay_seconds=10)
    session = service.create("battle")
    service.add_ai(session.id, Level.EASY)
    service.add_ai(session.id, Level.EASY)

    service.delete(session.id)

    assert publisher.closed == [session.id]
    assert service._ai_tasks == {}
    with pytest.raises(SessionNotFoundError):
        service.get(session.id)
    with pytest.raises(SessionNotFoundError):
        service.delete(session.id)


async def test_session_limit(publisher):
    service = make_service(publisher, max_sessions=2)
    service.create("a")
    service.create("b")
    with pytest.raises(TooManySessionsError):
        service.create("c")


async def test_expired_sessions_are_removed(publisher, clock):
    service = make_service(publisher, clock=clock, max_sessions=1, session_ttl_seconds=60)
    old = service.create("old")
    clock.now += 61
    assert service.list() == []
    assert publisher.closed == [old.id]
    service.create("new")  # room again


async def test_list_filters_and_sorts(publisher, clock):
    service = make_service(publisher, clock=clock)
    waiting = service.create("waiting")
    clock.now += 1
    playing = service.create("playing")
    service.join(playing.id, "a")
    service.join(playing.id, "b")

    assert service.list() == [playing, waiting]
    assert service.list(SessionStatus.WAITING) == [waiting]
    assert service.list(SessionStatus.PLAYING) == [playing]


async def test_shutdown_closes_everything(publisher):
    service = make_service(publisher)
    a, b = service.create("a"), service.create("b")
    await service.shutdown()
    assert sorted(publisher.closed) == sorted([a.id, b.id])
    assert service.list() == []


async def test_default_mods(publisher):
    service = make_service(publisher, default_mods=["dual_colors"])
    assert service.create("default").mod_names == ["dual_colors"]
    assert service.create("classic", mods=[]).mod_names == []


def test_default_mods_must_exist():
    with pytest.raises(ValueError):
        Settings(default_mods=["nope"], _env_file=None)


async def test_abandon_during_the_game(publisher):
    service = make_service(publisher)
    session = service.create("game")
    alice = service.join(session.id, "alice")
    bob = service.join(session.id, "bob")
    service.move(session.id, alice.token, 3)

    service.abandon(session.id, alice.token)

    assert session.status is SessionStatus.WON
    assert session.winner is bob
    payload = publisher.events[-1][1].payload
    assert publisher.events[-1][1].type is EventType.GAME_OVER
    assert payload["abandoned_by_id"] == alice.id and payload["winner_id"] == bob.id
    assert publisher.closed == [session.id]
    with pytest.raises(GameOverError):
        service.abandon(session.id, bob.token)


async def test_abandon_while_waiting_closes_the_session(publisher):
    service = make_service(publisher)
    session = service.create("game")
    alice = service.join(session.id, "alice")
    service.abandon(session.id, alice.token)
    assert publisher.closed == [session.id]
    with pytest.raises(SessionNotFoundError):
        service.get(session.id)


async def test_abandon_against_ai(publisher):
    service = make_service(publisher)
    session = service.create("game")
    service.add_ai(session.id, Level.EASY)
    alice = service.join(session.id, "alice")
    service.abandon(session.id, alice.token)
    await service.wait_for_ai(session.id)
    assert session.status is SessionStatus.WON
    assert session.winner.kind is PlayerKind.AI



async def test_ai_drops_its_move_when_the_human_abandons(publisher):
    started, release = threading.Event(), threading.Event()

    class SlowStrategy:
        def choose(self, position):
            started.set()
            release.wait(5)
            return 0

    service = make_service(publisher, strategy=SlowStrategy())
    session = service.create("game")
    service.add_ai(session.id, Level.EASY)  # AI moves first
    alice = service.join(session.id, "alice")
    await anyio.to_thread.run_sync(started.wait, 5)

    service.abandon(session.id, alice.token)
    release.set()
    await service.wait_for_ai(session.id)

    assert session.game.moves == []
    assert session.status is SessionStatus.WON



# AI suggestion mod

async def test_suggestions_for_each_human_turn(publisher):
    levels = []

    def factory(level):
        levels.append(level)
        return ColumnStrategy(6, 5, 4, 3, 2, 1, 0)

    service = GameService(Settings(ai_move_delay_seconds=0, _env_file=None), publisher, clock=Clock(),
                          strategy_factory=factory)
    session = service.create("game", mods=["ai_suggestion"])
    alice = service.join(session.id, "alice")
    service.join(session.id, "bob")
    await service.wait_for_suggestion(session.id)
    assert session.suggestion == 6
    assert publisher.types()[-1] is EventType.SUGGESTION
    assert publisher.events[-1][1].payload["suggestion"] == 6

    service.move(session.id, alice.token, 0)
    assert publisher.events[-1][1].payload["suggestion"] is None, "a move clears the suggestion"
    await service.wait_for_suggestion(session.id)
    assert publisher.types()[-2:] == [EventType.MOVE, EventType.SUGGESTION]
    assert levels == [Level.HARD, Level.HARD]


async def test_no_suggestions_for_the_ai(publisher):
    service = make_service(publisher)
    session = service.create("game", mods=["ai_suggestion"])
    alice = service.join(session.id, "alice")
    service.add_ai(session.id, Level.EASY)
    await service.wait_for_suggestion(session.id)
    service.move(session.id, alice.token, 0)
    await service.wait_for_ai(session.id)
    await service.wait_for_suggestion(session.id)
    assert publisher.types() == [EventType.PLAYER_JOINED] * 2 + [EventType.SUGGESTION, EventType.MOVE,
                                                                   EventType.MOVE, EventType.SUGGESTION]


async def test_no_suggestions_without_the_mod(publisher):
    service = make_service(publisher)
    session = service.create("game")
    alice = service.join(session.id, "alice")
    service.join(session.id, "bob")
    service.move(session.id, alice.token, 0)
    assert service._suggestion_tasks == {}
    assert EventType.SUGGESTION not in publisher.types()


async def test_a_suggestion_found_too_late_is_dropped(publisher):
    started, release = threading.Event(), threading.Event()

    class SlowFirstStrategy:
        calls = 0

        def choose(self, position):
            SlowFirstStrategy.calls += 1
            if SlowFirstStrategy.calls == 1:
                started.set()
                release.wait(5)
            return 3

    service = make_service(publisher, strategy=SlowFirstStrategy())
    session = service.create("game", mods=["ai_suggestion"])
    alice = service.join(session.id, "alice")
    service.join(session.id, "bob")
    await anyio.to_thread.run_sync(started.wait, 5)

    service.move(session.id, alice.token, 0)  # before the suggestion for alice is found
    release.set()
    await service.wait_for_suggestion(session.id)
    await anyio.sleep(0.05)  # the first search's thread ends

    assert publisher.types().count(EventType.SUGGESTION) == 1, "only bob's"
    assert session.suggestion == 3 and session.current_player.name == "bob"


async def test_delete_stops_the_suggestion(publisher):
    service = make_service(publisher)
    session = service.create("game", mods=["ai_suggestion"])
    service.join(session.id, "alice")
    service.join(session.id, "bob")
    service.delete(session.id)
    assert service._suggestion_tasks == {}
