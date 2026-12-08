import json

import anyio
import pytest

from connect4_api.domain.errors import SessionNotFoundError
from connect4_api.events import EricPublisher, Event, EventType

pytestmark = pytest.mark.anyio


def snapshot():
    return Event(EventType.SNAPSHOT, {"n": 0})


async def collect(stream, limit=10) -> list[dict]:
    items = []
    with anyio.fail_after(3):
        async for item in stream:
            items.append(item)
            if len(items) == limit:
                break
    return items


async def test_stream_starts_with_snapshot_and_ends_on_close():
    publisher = EricPublisher()
    publisher.open("s")
    stream = publisher.subscribe("s", snapshot)

    async def produce():
        await anyio.sleep(0.05)
        publisher.publish("s", Event(EventType.MOVE, {"n": 1}))
        publisher.close("s")

    async with anyio.create_task_group() as tg:
        tg.start_soon(produce)
        items = await collect(stream)

    assert [(i["event"], json.loads(i["data"])) for i in items] == [
        ("snapshot", {"n": 0}),
        ("move", {"n": 1}),
        ("session_closed", {"session_id": "s"}),
    ]


async def test_every_subscriber_gets_every_event():
    publisher = EricPublisher()
    publisher.open("s")
    streams = [publisher.subscribe("s", snapshot) for _ in range(2)]
    results = {}

    async def consume(i):
        results[i] = await collect(streams[i])

    async with anyio.create_task_group() as tg:
        for i in range(2):
            tg.start_soon(consume, i)
        await anyio.sleep(0.05)
        assert publisher.subscriber_count("s") == 2
        publisher.publish("s", Event(EventType.MOVE, {}))
        publisher.close("s")

    for items in results.values():
        assert [i["event"] for i in items] == ["snapshot", "move", "session_closed"]


async def test_subscription_is_removed_when_the_client_leaves():
    publisher = EricPublisher()
    publisher.open("s")
    stream = publisher.subscribe("s", snapshot)
    assert (await anext(stream))["event"] == "snapshot"
    assert publisher.subscriber_count("s") == 1
    await stream.aclose()
    assert publisher.subscriber_count("s") == 0


async def test_game_over_is_the_last_event_and_deletes_the_channel():
    publisher = EricPublisher()
    publisher.open("s")
    channel = publisher._channels.get("s")
    stream = publisher.subscribe("s", snapshot)

    async def produce():
        await anyio.sleep(0.05)
        assert publisher.subscriber_count("s") == 1
        publisher.publish("s", Event(EventType.MOVE, {"n": 1}))
        publisher.close("s", Event(EventType.GAME_OVER, {"n": 2}))

    async with anyio.create_task_group() as tg:
        tg.start_soon(produce)
        items = await collect(stream)

    assert [i["event"] for i in items] == ["snapshot", "move", "game_over"]
    assert not publisher.is_open("s")
    assert list(channel.get_connections()) == []  # each stream removed its connection once done


async def test_subscribing_after_close_gives_the_first_event_only():
    publisher = EricPublisher()
    publisher.open("s")
    publisher.close("s")
    assert [i["event"] for i in await collect(publisher.subscribe("s", snapshot))] == ["snapshot"]


async def test_unknown_session():
    publisher = EricPublisher()
    with pytest.raises(SessionNotFoundError):
        publisher.publish("nope", snapshot())
    with pytest.raises(SessionNotFoundError):
        publisher.subscriber_count("nope")
    publisher.close("nope")  # closing twice or unknown is harmless
