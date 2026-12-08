# Garbanzo: architecture and design

This document explains how the server is built and why. The [README](../README.md) covers running it and using the
API. The class diagram is [`class-diagram.excalidraw`](class-diagram.excalidraw): open it at
[excalidraw.com](https://excalidraw.com) (*Open* → pick the file) or with the VS Code Excalidraw extension.

## 1. Goals and constraints

- **Correct rules, easy to test.** v2 replaced a monolithic, hard-to-test v1 (a single `api_entities.py`, easyAI,
  eric 0.7). The core rules are pure Python so they can be tested without a server.
- **Real time for everyone.** Players, spectators and remote bots all follow a game through the same SSE stream.
- **Rule variants without forking the rules.** Variants ("mods") plug into the game. They don't edit it.
- **AI that doesn't freeze the server.** The search must never block the event loop, and it must stay fast on
  large boards.
- **Small and in-memory.** It runs as one process with one replica. There is no database or broker for now
  (see [§10](#10-trade-offs-and-limits)).

## 2. Layers

```
api/ (FastAPI)        routes · request schemas · error mapping · app factory
views.py              the session representation shared by REST and SSE
─────────────────────────────────────────────────────────────────────────────
service.py            GameService: use cases, AI scheduling, publishing
sessions.py           Session (a table: two seats + one game), Player
ai.py                 MoveStrategy, NegamaxStrategy, evaluation
events.py             EventPublisher port + eric-sse adapter
─────────────────────────────────────────────────────────────────────────────
domain/               Board, Game, Mod hooks, errors (no I/O, no framework)
mods/                 concrete mods + registry
```

Dependencies point downwards. `domain/` imports nothing from the rest of the package. `mods/` depends only on
`domain/`. FastAPI and eric-sse are each used in a single place (`api/` and `events.py`), so changing either
library touches one module.

## 3. Domain

### Board: columns as stacks

`Board` stores each column as a Python list, used as a stack. Dropping a disc is an `append`, and the disc's row is
the column's length, so the code never scans for the lowest free cell. `undo(column)` is a `pop`. The AI uses it to
explore moves **in place** (make/unmake) instead of copying the board at every node.

`winning_lines(column)` checks only the four directions through the **top disc of the column just played**. A new
line can only pass through the last disc, so a win check costs O(connect length) rather than a full-board scan. It
returns the lines by color: a wildcard disc (`WILDCARD = -1`, the wildcard mod) counts as any color, so it may complete
lines of several colors at once. It then tries only the colors found next to it, past other wildcards.

**Two coordinate systems, converted in one place.** The domain uses `(column, row)` with row 0 at the **bottom**,
where discs land. Clients want the grid top row first, as it is displayed. `Board.to_rows()` and the `cell()` helper
in `SessionView.of` are the only conversion points. Nothing else in the code flips rows.

Size limits live in the domain (`MIN_SIZE = 4`, `MAX_SIZE = 24`). The API has its own, smaller limit
(`MAX_REQUESTED_SIZE = 15`). The gap is deliberate: the domain allows what mods might need, and the API limits what
clients can request.

### Palette: cells hold colors, not players

Cells store a **color**. A `Palette` maps each disc (player) to the colors it can drop. The classic palette is
`{1: (1,), 2: (2,)}`, so color and player are the same thing. Win detection only ever compares colors (*four of the
same color*), so a variant where a player owns several colors needs **no change to the win check**. The `owner(color)`
method and `ai.owners(palette)` map colors back to players where needed.

### Game: a small state machine with hooks

```
NOT_STARTED ──start()──▶ IN_PROGRESS ──play()/abandon()──▶ WON | DRAW
```

`Game.play()` is the only place that changes the board during play. It validates the call (started, not over, right
player), drops the disc, updates the status, then calls the mod hooks. Errors are domain exceptions
(`NotYourTurnError`, `ColumnFullError`, …) that know nothing about HTTP.

`Game.position()` returns a `Position`: a frozen snapshot holding a **copy** of the board, the player to move, the
color to play, the palette, and the colors already announced for each player's next turn. A strategy needs only this to choose a move. Because it is a copy, the search can run
on another thread without locks (see [§6](#6-concurrency-model)).

`Game` takes an injectable `random.Random`, so mods that draw randomly can be tested with a fixed seed.

## 4. Mods: hooks and a registry

**Pattern: Template Method / lifecycle hooks, plus Registry.**

`domain.mods.Mod` is a base class with no-op hooks:

| Hook | When | Typical use |
|---|---|---|
| `on_attach(game)` | game created | set `game.palette`, replace the empty board |
| `on_game_start(game)` | both seats taken, all mods attached | change `game.draws`, how turn colors are drawn |
| `on_turn_start(game)` | before each turn, after the game drew the player's following color | override `game.next_colors` |
| `on_move(game, move)` | after a drop, status updated | |
| `on_game_over(game)` | won / drawn / abandoned | |

A mod overrides only what it needs. Hooks run in the order the mods were given. Each hook receives the `Game`, which
the mod may change. After `on_turn_start` the game checks one **invariant**: the current color, and each announced
color, must be one its player may be given (`game.draws`). A buggy mod fails loudly instead of corrupting the game.

**Colors are announced one turn ahead, per player.** `game.next_colors` maps each player to the color of their next
turn. When a player's turn starts, the game makes their announced color the `current_color` and draws the color of
that player's following turn, with `game.rng`, from **`game.draws`**: for each player, the colors it may be given, as
equally likely entries (a repeated color is likelier). By default `draws` is the palette, so a player is given its own
colors; in a classic game, always its only one.

**Mods combine through `draws`.** Mods set the palette in `on_attach` and reshape `draws` in `on_game_start`, which
runs once every mod is attached, so they compose whatever order they were given in. `DualColors` only installs the
palette `{1: (1, 3), 2: (2, 4)}`. `OpponentColors` rebuilds `draws` from it: each player's own colors keep 3/4 of the
entries and the opponent's colors get 1/4, so alone it gives `{1: (1, 1, 1, 2), 2: (2, 2, 2, 1)}` and with
`DualColors` a forced color is one of the opponent's two. Since a line wins for the **owner of its color**
(`game.owner`), not for whoever dropped the last disc, a forced color can give the opponent the game. `Wildcard` adds
the wildcard to `draws` with a 1/8 share. Nobody owns it, so `line_winner` decides wins: each line wins for the owner of
its color, and when a wildcard completes lines of both players, the player who dropped it wins.

**Mods are data on the wire, code on the server.** Clients choose mods **by name**. `mods.REGISTRY` maps names to
classes, and `create_mods(names)` builds fresh instances, removes duplicates while keeping order, and raises
`UnknownModError` for unknown names. No code is ever accepted through the API.

**Self-describing mods.** A mod declares its `name`, `title`, optional `suggested_board`, and a docstring.
`ModView.of` turns these into the `GET /mods` response, and the web client builds its checkboxes and default board
size from that response. A new mod is one class plus one line in the registry, with no client change.

`Settings.default_mods` is checked against the registry when settings load, so a misconfigured deployment fails at
startup instead of on the first request.

## 5. AI

**Pattern: Strategy.** `MoveStrategy` is a `Protocol` with one method, `choose(position) -> column`. Neither the
service nor sessions know how a move is chosen. Tests plug in `ColumnStrategy` and `FailingStrategy`. Remote bots
don't need a strategy at all: they are ordinary players with a token.

`NegamaxStrategy` combines several standard techniques:

- **Negamax with alpha-beta pruning.** One function serves both sides, because a position worth *v* for one player
  is worth *−v* for the other.
- **Expectiminimax for random colors.** When a player may be given several colors, their next turn is a *chance
  node*, and `_Search._turn` averages over the possible colors, weighted by their share of `Position.draws`.
  Completing a line of the opponent's color scores as a loss, and so does a wildcard completing only theirs. Alpha-beta cannot prune across a chance node, so the search
  depth drops by `CHANCE_DEPTH_PENALTY = 2` to keep a similar speed. Announced colors are the exception: the
  opponent's reply and the player's own next turn (`Position.next_colors`) are searched with their known color.
- **Iterative deepening with a time budget.** The search runs at depth 1, then 2, and so on up to the level's depth
  (easy 2, medium 4, hard 6). It checks the clock every 256 nodes. When time is up (2 s by default), it raises
  `_OutOfTime`, which unwinds the whole recursion at once, and the deepest **completed** search decides. Depth 1
  never times out, so a move is always found. The search stops early once it finds a forced win.
- **Center-first move ordering.** Central columns belong to the most windows of four, so they tend to be the best
  moves. Trying them first makes pruning cut off more of the tree.
- **Random tie-breaking.** The root searches each move with the window `(best − 1, ∞)`, so moves that tie with the
  best score get exact scores. One tied move is picked at random, so games vary. A seeded `rng` makes play
  reproducible.
- **Win timing.** A completed line scores `WIN_SCORE + depth`. A win found at shallower depth has more depth left,
  so it scores higher and the AI takes the quickest win.

**Evaluation (`evaluate`).** It scans every window of four cells (`_windows`, cached per board size):

1. If the side to move has a **playable threat** (three of its color plus a reachable empty cell), it wins now:
   `FORCED_WIN_SCORE`.
2. If the opponent has **two playable threats** of one color, only one can be blocked. That's a loss, weighted by the
   chance the opponent draws that color.
3. Otherwise the score adds threats (30), pairs (3, plus 6 for each empty cell playable now, 3 when one disc is missing below) and
   central discs (2), symmetric for both sides. A pair that can grow soon weighs much more than one high up the board:
   this keeps, for example, a disc forced in the opponent's color away from their lines.

Mixed-color windows are skipped. That one rule makes the evaluation correct for every palette.

## 6. Concurrency model

**Rule: all state changes happen on the event loop. Only the pure search runs on a thread.**

- `GameService._schedule_ai` starts at most **one AI task per session**, which loops while the current player is an
  AI. An AI battle is that loop playing the whole game.
- The search runs through `asyncio.to_thread(strategy.choose, game.position())`. It works on a board copy, so
  nothing is shared with the event loop.
- After the `await`, the task **checks again** that the session still exists and the same player is still to move.
  The session may have been deleted, or the game abandoned, while the AI was thinking. If so, the move is dropped.
- `_remove` cancels the session's AI task. An exception raised by a strategy is logged and doesn't crash the service.
- A configurable `ai_move_delay_seconds` makes AI moves easy to watch.
- Suggestions (`ai_suggestion` mod) follow the same rule: `_schedule_suggestion` starts a task at each human turn, at
  most one per session (a new turn cancels the previous one), whose search runs on a thread. The result is kept only
  if the session is still playing the same turn (same number of moves); every move clears the suggestion.

So the service needs no locks. Requests and AI moves are serialized by the event loop.

## 7. Real-time events

**Pattern: Ports and Adapters.** `EventPublisher` is a `Protocol` (the port) with `open`, `publish`, `close` and
`subscribe`. `EricPublisher` is the eric-sse adapter. The service only knows the port, and the service tests use a
`FakePublisher` that records events.

- **One channel per session, while it can change.** The channel is opened with the session and deleted as soon as
  nothing can happen any more: when the game ends, or when the session is closed first. A finished session stays
  readable over REST until it expires or is deleted, but holds no eric-sse resources.
- **Every event carries the full state** (`SessionView`), not a diff. Clients never apply patches. They replace their
  state with each event, so a missed or duplicated event can't put them out of sync. REST responses and events have
  the same shape, so clients parse one format.
- **No missed events at subscribe time.** `subscribe(session_id, first)` registers the connection first and **then**
  calls `first()` to build the snapshot. Any event published after the snapshot is already queued for this
  subscriber. Building the snapshot before subscribing could lose the events published in between.
- **Clean stream end.** `close(session_id, last)` broadcasts a last event (`game_over` when the game ends,
  `session_closed` by default), then deletes the channel through eric-sse's `ChannelContainer.rm`. The
  `_SubscriberListener` stops each connection after delivering a last event, so clients receive it, then the stream
  ends and removes its own connection (listener and queue) with `channel.remove_connection`. Connections aren't removed
  by `close` itself: that would cut the last event off. Subscribing to a closed session yields only its snapshot. App
  shutdown closes every session, so no stream is left hanging.
- `SessionChannel.adapt` converts eric messages to sse-starlette dicts (`{"event", "data"}`), and errors to an
  `error` event.

## 8. Application service and API

**`GameService` (application service).** It holds the use cases, split into queries (`get`, `list`) and commands
(`create`, `join`, `add_ai`, `move`, `abandon`, `delete`). Every command that changes state publishes an event. Its
collaborators are injected through the constructor: `Settings`, `EventPublisher`, a `clock` and a
`strategy_factory`. Tests use them to control time (session expiry), events and AI moves.

**Sessions expire lazily.** Expired sessions are removed when `create` or `list` runs. A background sweeper isn't
needed at this scale.

**`Session` vs `Game`.** `Game` holds the rules between disc 1 and disc 2. `Session` holds the table: an id, a name,
seats, players and tokens. The game starts automatically when the second seat is taken. `Session.status` maps the
domain's `GameStatus` to the API's `SessionStatus` (`waiting`/`playing`/…), so domain names can change without
changing the API.

**Views (DTO / presenter).** `views.py` holds Pydantic models with `of(...)` named constructors that read domain
objects. It is the only module that decides how a session looks from outside, including coordinate flipping and
mapping discs to player ids.

**API layer.**
- **App factory** (`create_app(settings)`). Each test builds an isolated app with its own settings. The service and
  publisher are stored on `app.state` and injected into routes with `Depends`.
- **Central error mapping.** `api/errors.py` maps each `GarbanzoError` subclass to an HTTP status in a single table,
  and the response body is always `{"error", "message"}`. Domain code raises meaningful exceptions and never sees
  HTTP.
- **Request schemas** validate input at the edge (name length, board size, column ≥ 0). The domain checks again
  for its own invariants.

## 9. Identity and security

- Joining returns a **token** (`secrets.token_urlsafe(24)`) **once**. Moves and abandon require it in
  `X-Player-Token`. Tokens are compared with `secrets.compare_digest`. AI players have no token, so clients can't
  move for them.
- Public views expose player **ids**, never tokens.
- **Remote bots are players.** v1 had dedicated distributed-AI plumbing. v2 removed it: a bot joins, listens to the
  stream and posts moves like anyone else. The companion `connect4-ai-player` repo works this way.
- Abuse limits: `max_sessions` (503 when reached) and a session TTL.
- The Docker image runs as a non-root user on a read-only filesystem, with a healthcheck.

## 10. Trade-offs and limits

| Choice | Benefit | Cost |
|---|---|---|
| In-memory sessions and channels | no infrastructure, simple | one replica only, state lost on restart |
| Full-state events | clients can't get out of sync, one format | larger payloads (negligible at this board size) |
| Mods as server-side classes | safe, typed, testable | adding one requires a deploy |
| Search in a thread | event loop stays responsive | the GIL limits parallel AI games on one CPU; a process pool is the next step |
| Lazy expiry | no background task | an idle server keeps expired sessions until the next `create`/`list` |

Known coupling: `sessions.py` imports `Level` and `MoveStrategy` from `ai.py`. Moving the `MoveStrategy` protocol into
the domain would remove that dependency if the AI ever grows into its own package.

Scaling out would mean replacing two adapters: the session store (e.g. Redis) and the `EventPublisher` (a
broker-backed eric channel). The service and the domain would stay the same.

## 11. Testing strategy

- `tests/unit`: the board (drawn as text with `board_from`), game rules, mods (seeded rng), AI (tactical positions:
  take a win, block a threat, spot an open three), sessions, the service with `FakePublisher`, a fake `Clock` and
  scripted strategies, and the real eric channels.
- `tests/api`: HTTP tests against `create_app` with httpx, including SSE streams.
- Run `uv run pytest --cov`. The goal is useful coverage of behavior, not testing every line.
