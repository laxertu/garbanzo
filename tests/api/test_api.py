import json

import anyio
import httpx
import pytest

from garbanzo.api.app import create_app
from garbanzo.settings import Settings

pytestmark = pytest.mark.anyio


@pytest.fixture
def app():
    return create_app(Settings(ai_move_delay_seconds=0, max_sessions=3, _env_file=None))


@pytest.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture
def service(app):
    return app.state.service


async def create(client, **body) -> dict:
    response = await client.post("/sessions", json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def join(client, session_id, name) -> dict:
    response = await client.post(f"/sessions/{session_id}/players", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


async def move(client, session_id, token, column) -> httpx.Response:
    return await client.post(f"/sessions/{session_id}/moves", json={"column": column},
                             headers={"X-Player-Token": token})


async def test_full_human_game(client):
    session = await create(client, name="friendly", mods=[])
    assert session["status"] == "waiting"
    assert len(session["board"]) == 6 and len(session["board"][0]) == 7

    alice = await join(client, session["id"], "alice")
    bob = await join(client, session["id"], "bob")
    sid = session["id"]

    for player, column in [(alice, 0), (bob, 6), (alice, 1), (bob, 6), (alice, 2), (bob, 6)]:
        assert (await move(client, sid, player["token"], column)).status_code == 200

    final = (await move(client, sid, alice["token"], 3)).json()
    assert final["status"] == "won"
    assert final["winner_id"] == alice["player"]["id"]
    assert len(final["winning_cells"]) == 4

    assert (await client.get(f"/sessions/{sid}")).json() == final


async def test_human_vs_ai(client, service):
    sid = (await create(client))["id"]
    alice = await join(client, sid, "alice")
    ai = (await client.post(f"/sessions/{sid}/ai", json={"level": "easy"})).json()
    assert ai["kind"] == "ai" and ai["disc"] == 2

    await move(client, sid, alice["token"], 3)
    await service.wait_for_ai(sid)

    state = (await client.get(f"/sessions/{sid}")).json()
    assert sum(cell != 0 for row in state["board"] for cell in row) == 2
    assert state["current_player_id"] == alice["player"]["id"]


async def test_ai_battle(client, service):
    sid = (await create(client, columns=5, rows=4))["id"]
    await client.post(f"/sessions/{sid}/ai", json={"level": "easy"})
    await client.post(f"/sessions/{sid}/ai", json={"level": "medium"})
    await service.wait_for_ai(sid)
    assert (await client.get(f"/sessions/{sid}")).json()["status"] in ("won", "draw")


async def test_list_and_delete(client):
    a = (await create(client, name="a"))["id"]
    b = (await create(client, name="b"))["id"]
    await join(client, b, "x")
    await join(client, b, "y")

    listed = (await client.get("/sessions")).json()
    assert {s["id"] for s in listed} == {a, b}
    assert [s["id"] for s in (await client.get("/sessions", params={"status": "waiting"})).json()] == [a]

    assert (await client.delete(f"/sessions/{a}")).status_code == 204
    assert (await client.get(f"/sessions/{a}")).status_code == 404


@pytest.mark.parametrize("request_body, expected_status", [
    ({"columns": 3}, 422),
    ({"columns": 15, "rows": 12}, 201),
    ({"rows": 16}, 422),
    ({"name": ""}, 422),
])
async def test_create_validation(client, request_body, expected_status):
    assert (await client.post("/sessions", json=request_body)).status_code == expected_status


async def test_error_responses(client):
    sid = (await create(client, columns=4, rows=4))["id"]
    alice = await join(client, sid, "alice")

    response = await move(client, sid, alice["token"], 0)
    assert response.status_code == 409
    assert response.json() == {"error": "GameNotStartedError", "message": "Waiting for an opponent"}

    bob = await join(client, sid, "bob")
    assert (await join_status(client, sid)) == 409
    assert (await move(client, sid, bob["token"], 0)).status_code == 409  # not bob's turn
    assert (await move(client, sid, "forged", 0)).status_code == 403
    assert (await move(client, sid, alice["token"], 4)).status_code == 422
    assert (await client.post(f"/sessions/{sid}/moves", json={"column": 0})).status_code == 422  # no token
    assert (await client.get("/sessions/nope")).status_code == 404

    for token in (alice, bob, alice, bob):
        await move(client, sid, token["token"], 0)
    assert (await move(client, sid, alice["token"], 0)).json()["error"] == "ColumnFullError"


async def join_status(client, sid) -> int:
    return (await client.post(f"/sessions/{sid}/players", json={"name": "late"})).status_code


async def test_session_limit(client):
    for _ in range(3):
        await create(client)
    assert (await client.post("/sessions", json={})).status_code == 503


async def test_event_stream(client, service):
    sid = (await create(client))["id"]

    async def play_and_close():
        await anyio.sleep(0.1)
        await join(client, sid, "alice")
        await client.delete(f"/sessions/{sid}")

    async with anyio.create_task_group() as tg:
        tg.start_soon(play_and_close)
        with anyio.fail_after(5):
            response = await client.get(f"/sessions/{sid}/events")

    assert response.status_code == 200
    events = parse_sse(response.text)
    assert [e for e, _ in events] == ["snapshot", "player_joined", "session_closed"]
    assert events[1][1]["players"][0]["name"] == "alice"


async def test_event_stream_ends_with_the_game(client, app):
    sid = (await create(client, mods=[]))["id"]
    alice = await join(client, sid, "alice")
    bob = await join(client, sid, "bob")

    async def play():
        await anyio.sleep(0.1)
        for player, column in [(alice, 0), (bob, 6), (alice, 1), (bob, 6), (alice, 2), (bob, 6), (alice, 3)]:
            await move(client, sid, player["token"], column)

    async with anyio.create_task_group() as tg:
        tg.start_soon(play)
        with anyio.fail_after(5):
            response = await client.get(f"/sessions/{sid}/events")

    events = parse_sse(response.text)
    assert [e for e, _ in events] == ["snapshot"] + ["move"] * 7 + ["game_over"]
    assert events[-1][1]["status"] == "won"
    assert not app.state.publisher.is_open(sid)

    # The finished game can still be looked at: its stream is just the snapshot
    with anyio.fail_after(5):
        response = await client.get(f"/sessions/{sid}/events")
    assert [e for e, _ in parse_sse(response.text)] == ["snapshot"]
    assert (await client.get(f"/sessions/{sid}")).json()["status"] == "won"
    assert (await client.delete(f"/sessions/{sid}")).status_code == 204


async def test_event_stream_unknown_session(client):
    assert (await client.get("/sessions/nope/events")).status_code == 404


async def test_client_and_health(client):
    assert "<html" in (await client.get("/")).text.lower()
    assert (await client.get("/health")).json() == {"status": "ok", "sessions": 0}


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line and not line.startswith(":"))
        if "event" in fields:
            events.append((fields["event"], json.loads(fields["data"])))
    return events


async def test_dual_colors_session(client, service):
    session = await create(client, mods=["dual_colors"], columns=10, rows=9)
    assert session["mods"] == ["dual_colors"]
    assert (session["columns"], session["rows"]) == (10, 9)
    assert len(session["board"]) == 9 and len(session["board"][0]) == 10
    sid = session["id"]
    alice = await join(client, sid, "alice")
    assert alice["player"]["colors"] == [1, 3]
    await client.post(f"/sessions/{sid}/ai", json={"level": "easy"})

    state = (await client.get(f"/sessions/{sid}")).json()
    assert state["current_color"] in (1, 3)
    alice_next = state["players"][0]["next_color"]
    assert alice_next in (1, 3) and state["players"][1]["next_color"] in (2, 4)
    after = (await move(client, sid, alice["token"], 3)).json()
    assert after["last_move"]["color"] == state["current_color"]
    assert after["board"][-1][3] == state["current_color"]
    await service.wait_for_ai(sid)
    state = (await client.get(f"/sessions/{sid}")).json()
    if state["status"] == "playing":
        assert state["current_color"] == alice_next


async def test_combined_mods_session(client, service):
    session = await create(client, mods=["opponent_colors", "dual_colors"], columns=10, rows=9)
    sid = session["id"]
    alice = await join(client, sid, "alice")
    await client.post(f"/sessions/{sid}/ai", json={"level": "easy"})
    state = (await client.get(f"/sessions/{sid}")).json()
    alice_view, ai_view = state["players"]
    assert alice_view["colors"] == [1, 3]
    assert alice_view["turn_colors"][:2] in ([1, 3], [3, 1]) and set(alice_view["turn_colors"]) == {1, 2, 3, 4}
    assert set(ai_view["turn_colors"]) == {1, 2, 3, 4}
    for column in range(4):
        if state["status"] != "playing":
            break
        state = (await move(client, sid, alice["token"], column)).json()
        await service.wait_for_ai(sid)
        state = (await client.get(f"/sessions/{sid}")).json()


async def test_threat_alerts_for_the_player_to_move(client):
    sid = (await create(client, mods=["threat_alert"]))["id"]
    alice, bob = await join(client, sid, "alice"), await join(client, sid, "bob")
    for token, column in ((alice, 0), (bob, 6), (alice, 1), (bob, 6), (alice, 2)):
        state = (await move(client, sid, token["token"], column)).json()
    # Bob to move: alice's red a, b, c leaves d1 playable
    assert state["alerts"] == [{"column": 3, "row": 5, "color": 1, "playable": True}]
    state = (await move(client, sid, bob["token"], 3)).json()
    assert state["alerts"] == []


async def test_no_alerts_without_the_mod(client):
    sid = (await create(client, mods=[]))["id"]
    alice, bob = await join(client, sid, "alice"), await join(client, sid, "bob")
    for token, column in ((alice, 0), (bob, 6), (alice, 1), (bob, 6), (alice, 2)):
        state = (await move(client, sid, token["token"], column)).json()
    assert state["alerts"] == []


async def test_ai_suggestion_for_the_player_to_move(client, service):
    sid = (await create(client, mods=["ai_suggestion"]))["id"]
    alice, bob = await join(client, sid, "alice"), await join(client, sid, "bob")
    await service.wait_for_suggestion(sid)
    for token, column in ((alice, 0), (bob, 6), (alice, 1), (bob, 6), (alice, 2)):
        state = (await move(client, sid, token["token"], column)).json()
        assert state["suggestion"] is None
        await service.wait_for_suggestion(sid)
    # Bob to move: alice's red a, b, c must be blocked in d
    assert (await client.get(f"/sessions/{sid}")).json()["suggestion"] == 3


async def test_skyline_shift_after_every_fourth_move(client):
    sid = (await create(client, mods=["skyline_shift"]))["id"]
    alice, bob = await join(client, sid, "alice"), await join(client, sid, "bob")
    for token, column in ((alice, 0), (bob, 6), (alice, 0)):
        state = (await move(client, sid, token["token"], column)).json()
        assert state["last_shift"] is None
    state = (await move(client, sid, bob["token"], 6)).json()
    shift = state["last_shift"]
    source, target = shift["source"], shift["target"]
    assert source["column"] in (0, 6) and target["column"] != source["column"]
    assert state["board"][source["row"]][source["column"]] == 0
    assert state["board"][target["row"]][target["column"]] == shift["color"]
    assert sum(cell != 0 for row in state["board"] for cell in row) == 4
    state = (await move(client, sid, alice["token"], 3)).json()
    assert state["last_shift"] is None, "only right after the move it followed"


async def test_classic_turn_colors(client):
    sid = (await create(client, mods=[]))["id"]
    alice = await join(client, sid, "alice")
    assert alice["player"]["turn_colors"] == [1]


async def test_unknown_mod(client):
    response = await client.post("/sessions", json={"mods": ["nope"]})
    assert response.status_code == 422
    assert response.json()["error"] == "UnknownModError"


async def test_list_mods(client):
    mods = (await client.get("/mods")).json()
    assert [(m["name"], m["title"]) for m in mods] == [
        ("dual_colors", "Dual colors"), ("opponent_colors", "Opponent's colors"), ("threat_alert", "Threat alert"),
        ("ai_suggestion", "AI suggestion"), ("skyline_shift", "Skyline shift"), ("wildcard", "Wildcard")]
    assert mods[0]["suggested_board"] == {"columns": 10, "rows": 9}
    assert mods[1]["suggested_board"] == {"columns": 15, "rows": 12}
    assert [m["experimental"] for m in mods] == [False, True, False, False, True, True]
    assert "two colors" in mods[0]["description"] and "\n" not in mods[0]["description"]


async def test_classic_is_the_default(client):
    assert (await create(client))["mods"] == []


async def test_abandon(client):
    sid = (await create(client))["id"]
    alice = await join(client, sid, "alice")
    bob = await join(client, sid, "bob")

    assert (await client.post(f"/sessions/{sid}/abandon", headers={"X-Player-Token": "forged"})).status_code == 403
    state = (await client.post(f"/sessions/{sid}/abandon", headers={"X-Player-Token": alice["token"]})).json()
    assert state["status"] == "won"
    assert state["winner_id"] == bob["player"]["id"]
    assert state["abandoned_by_id"] == alice["player"]["id"]
    assert (await client.post(f"/sessions/{sid}/abandon", headers={"X-Player-Token": bob["token"]})).status_code == 409


async def test_abandon_while_waiting(client):
    sid = (await create(client))["id"]
    alice = await join(client, sid, "alice")
    assert (await client.post(f"/sessions/{sid}/abandon", headers={"X-Player-Token": alice["token"]})).status_code == 200
    assert (await client.get(f"/sessions/{sid}")).status_code == 404
