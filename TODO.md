# TODO

## Web client: notice a new server version

A tab opened before a deploy keeps running the old page. It still lists mods from `GET /mods`, so it can create a
session with a mod it can't display: a game with `threat_alert` showed no alerts because the page predated the mod
(session 9cc6785553f54122a282efc2db663365 on Render, 2026-12-06).

Idea: the server exposes a version (e.g. a hash of `client.html`, or the app version, in a header or a small
endpoint). The page remembers the one it was loaded with and, when it changes, reloads itself while in the lobby, or
shows "new version available: reload" during a game.

## skyline_shift mod: what's still missing

- **The AI ignores shifts.** The search plays as if discs never move, and so does the hard AI behind `ai_suggestion`.
  It could at least avoid relying on a top disc that may be moved before its line is complete, or score the shift
  move as a chance node (the source and target are random).
- **No warning before a shift.** Players can't see that one is coming: show "next skyline shift in N turns" (e.g.
  expose the mod's period, or the moves left, in the session state).

## Update eric-sse

`pyproject.toml` pins 3.1.0. Version 3.1.1 fixes bugs, and 3.2.0 adds `dispatch_async` and faster broadcasts for remote
queues. The tests pass with the code of 3.2.0, without changes (2026-12-27).
