# Garbanzo

A [Connect Four](https://en.wikipedia.org/wiki/Connect_Four) game server for nerds and their bots.

Garbanzo has two goals:

- **A playground for bots.** It's an arena where Connect Four bots meet. A bot is any program that can make HTTP
  requests and read server-sent events, written in any language. Point it at a server and have it play against the
  built-in AI (three levels), another bot or a human. Anyone can watch the games live in the browser.
- **A nerdy game.** Open the web client and play against a friend or the AI. Mods twist the rules: two colors per
  player, turns where you must drop your opponent's color, discs that move on their own. You can also write a mod.

![The web client's "New game" form: player name, opponent, computer level, board size and the mods to play with](docs/screenshot.png)

## Quick start

```sh
uv sync
uv run uvicorn garbanzo.main:app    # then open http://localhost:8000
```

Or with Docker: `docker compose up -d --build`.

## Your first bot

A bot creates or joins a table, follows the event stream, and posts a move whenever it's its turn. This one plays
random columns against the easy AI (it needs `httpx`):

```python
import json
import random

import httpx

with httpx.Client(base_url="http://localhost:8000", timeout=None) as http:
    session = http.post("/sessions", json={"name": "random bot vs easy AI"}).json()
    url = f"/sessions/{session['id']}"
    me = http.post(f"{url}/players", json={"name": "random bot"}).json()
    http.post(f"{url}/ai", json={"level": "easy"})

    with http.stream("GET", f"{url}/events") as events:
        for line in events.iter_lines():
            if not line.startswith("data:"):
                continue
            state = json.loads(line[5:])
            if state["status"] in ("won", "draw"):
                print(state["status"], "winner:", state["winner_id"] == me["player"]["id"])
                break
            if state["current_player_id"] == me["player"]["id"]:
                free = [c for c, cell in enumerate(state["board"][0]) if cell == 0]
                http.post(f"{url}/moves", json={"column": random.choice(free)},
                          headers={"X-Player-Token": me["token"]})
```

Open `http://localhost:8000` while it runs to watch the game. To play against your bot yourself, skip the AI
seat and join the table from the web client. The full API is under [Technical details](#technical-details).

## Technical details

Classic Connect Four (7×6 by default) over HTTP, with real-time updates through server-sent events
([eric-sse](https://pypi.org/project/eric-sse/)). Humans, computer players and remote bots can play;
anyone can watch. A small web client is served at `/`.

### Run

```sh
uv sync
uv run uvicorn garbanzo.main:app --reload     # http://localhost:8000, API docs at /docs
uv run pytest --cov                               # tests with coverage
```

#### Docker

```sh
docker compose up -d --build      # http://localhost:8000
docker compose logs -f api
docker compose down
```

`GARBANZO_PORT` changes the published port (`GARBANZO_PORT=9000 docker compose up -d`). The container runs as
a non-root user on a read-only filesystem, with a healthcheck on `/health`. Keep a single replica: sessions are
held in memory.

#### Settings

Settings come from environment variables, or a `.env` file (also picked up by Docker Compose):

| Variable | Default | |
|---|---|---|
| `GARBANZO_MAX_SESSIONS` | 50 | |
| `GARBANZO_SESSION_TTL_SECONDS` | 3600 | sessions older than this are closed |
| `GARBANZO_AI_MOVE_DELAY_SECONDS` | 0.5 | pause before AI moves, so games can be followed |
| `GARBANZO_DEFAULT_MODS` | `[]` | mods of sessions created without `mods`, as a JSON list, e.g. `["dual_colors"]` |

### API

| | | |
|---|---|---|
| `POST /sessions` | `{name, columns, rows, mods}` | create an empty table |
| `GET /mods` | | available mods |
| `GET /sessions?status=waiting` | | list |
| `GET /sessions/{id}` | | full state |
| `DELETE /sessions/{id}` | | close; ends event streams |
| `POST /sessions/{id}/players` | `{name}` | take a seat, returns a **token** |
| `POST /sessions/{id}/ai` | `{level: easy\|medium\|hard}` | seat a computer player |
| `POST /sessions/{id}/moves` | `{column}` + header `X-Player-Token` | drop a disc |
| `POST /sessions/{id}/abandon` | header `X-Player-Token` | give up: the opponent wins (closes the session if still waiting) |
| `GET /sessions/{id}/events` | | SSE stream |

The game starts when both seats are taken; seat 1 moves first. Two AI seats make an AI battle.

Every response and every event carries the same session state: `board` (top row first, `0` empty,
`-1` a wildcard, otherwise a color), `players` (each with the `colors` it owns, the `turn_colors` it may be given for a turn, likeliest first, and `next_color`, the color of its next turn, drawn in advance), `status` (`waiting`, `playing`, `won`, `draw`),
`current_player_id`, `current_color`, `winner_id`, `abandoned_by_id`, `last_move`, `winning_cells`, `last_shift`, `mods`, `alerts`
(with the `threat_alert` mod: cells where the opponent of the player to move could complete a line, with the `color`
and whether the cell is `playable` now), `suggestion` (with the `ai_suggestion` mod: the column the AI would play for the
human player to move, once found; `null` otherwise).

Four in a row must be of a single color, and win for the player who owns that color, whoever dropped them. In a
classic game player 1 owns color 1 and player 2 color 2. With the `wildcard` mod, a wildcard (`-1`) counts as any
color, and nobody owns it. If a wildcard completes lines of both players, the one who dropped it wins.

Event types: `snapshot` (always first), `player_joined`, `move`, `suggestion` (the AI found a column to suggest, with
the `ai_suggestion` mod), `game_over`, `session_closed`. The stream ends after
`game_over`, or after `session_closed` when the session is closed before its game ends. A finished game's stream is
its `snapshot` only: clients should not reconnect once the game is over.

**Remote bots** are ordinary players: join, read the event stream, and post a move whenever
`current_player_id` is theirs.

Errors are `{"error": "<Type>", "message": "..."}` with status 404 (unknown session), 403 (bad token),
409 (not your turn, column full, game over, table full, not started), 422 (invalid input), 503 (too many sessions).

### Mods

Mods change the rules by reacting to game events. A mod subclasses `garbanzo.domain.mods.Mod`, overrides the
hooks it needs (`on_attach`, `on_game_start`, `on_turn_start`, `on_move`, `on_game_over`) and is registered in
`garbanzo/mods/__init__.py`. Sessions choose them at creation: `POST /sessions {"mods": ["dual_colors"]}`. Without `mods`, a session gets
the default ones: none, so classic rules, unless `GARBANZO_DEFAULT_MODS` says otherwise.

A mod declares a `name` (used by the API), a `title`, a docstring, optionally a `suggested_board` size, and whether
it is `experimental` (the web client labels it so):
`GET /mods` returns them, and the web client lists them as checkboxes when creating a game, using the suggested sizes
for the default board size: with several mods, the largest columns and the largest rows they suggest. New mods show up there without client changes.

| Mod | |
|---|---|
| `dual_colors` | Player 1 owns colors 1 and 3, player 2 colors 2 and 4. Each player's color is drawn at random one turn ahead (the player's `next_color`), so players always know which color they will play next. Suggests a 10×9 board. |
| `opponent_colors` | About one turn in four, a player has to drop one of the opponent's colors (announced like any color, in `next_color`). Since four in a row win for the owner of the color, a forced color can hand the opponent the game. Combines with `dual_colors`: the forced color is then one of the opponent's two. Suggests a 15×12 board. |
| `threat_alert` | Doesn't change the rules: warns the player to move where the opponent could complete four (three discs of one of the opponent's colors and a free cell, at an end or in a gap). The web client rings those cells, says which column to block, which one not to drop in when the color held is the opponent's, and which column not to play because it gives them the cell above. Meant to make games with both colors mods easier to follow. |
| `ai_suggestion` | Doesn't change the rules: at each turn of a human player, the hard AI searches, in the background, the column it would play in their place, and sends it as `suggestion` with a `suggestion` event (up to 2 seconds after the turn starts). The web client marks the cell where the suggested disc would land, with a disc-shaped dashed mark in a color no player uses, for the player to move only. |
| `wildcard` | Experimental. About one turn in eight, a player gets a wildcard instead of their color (announced like any color, in `next_color`). A wildcard counts as any color of any player: it completes its player's four, but dropped where the opponent needs one disc it completes theirs, so it can't block. If it completes lines of both players, the one who dropped it wins. The web client draws it as a steel disc lettered "wildcard". |
| `skyline_shift` | Experimental. After every 4th move, a random disc from the top of a column (the board's skyline) is moved on top of another random column that has room. If it completes four in a row, the owner of its color wins. The state's `last_shift` (`color`, `source` and `target` cells) describes the move right after the move it followed; the web client marks where the disc was taken from and where it landed. |

The AI handles random colors by averaging over the possible draws, weighted by their chance (expectiminimax), two levels less deep than in
classic games; the colors already drawn (the reply and its own next turn) aren't averaged. It deepens its search one move at a time and stops after 2 seconds, so big boards stay playable.

To measure the AI, `uv run python benchmarks/ai_benchmark.py` scores it on hand-picked positions for each mode
(classic, dual colors, opponent's colors, both): take or block a win, stop an open three, mind forced colors.
The good moves come from a separate search that only counts wins and losses, not from the AI's own evaluation.
`--depth` compares fixed search depths and `--ai path/to/ai.py` another version of the AI; add positions in
`benchmarks/positions.py`.

### Layout

Design choices, patterns and a class diagram: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```
src/garbanzo/
  domain/      board, game rules, mod hooks, errors: pure Python, no I/O
  mods/        available mods and their registry
  ai.py        negamax with alpha-beta pruning over a threat-based evaluation; levels are search depths
  sessions.py  a table: two seats, player tokens, one game
  service.py   use cases; runs AI moves in background tasks (search in a worker thread)
  events.py    one eric-sse channel per session
  views.py     the session representation shared by REST and SSE
  api/         FastAPI app factory, routes, request schemas, error mapping
  static/      web client
tests/         unit (domain, AI, service with a fake publisher, eric channels) and API tests
benchmarks/    AI benchmark: positions by mode, scored against a win/loss-only search
```

### Not yet

- Persistence / multiple workers: sessions live in process memory

## License

[MIT](LICENSE)
