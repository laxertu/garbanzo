import pytest

from connect4_api.ai import Level
from connect4_api.domain.errors import GameNotStartedError, InvalidTokenError, SessionFullError
from connect4_api.sessions import PlayerKind, Session, SessionStatus
from connect4_api.views import SessionView


class FixedStrategy:
    def choose(self, position):
        return 0


def test_waits_for_two_players():
    session = Session("s", created_at=0)
    alice = session.seat_human("alice")
    assert session.status is SessionStatus.WAITING
    assert session.current_player is None
    with pytest.raises(GameNotStartedError):
        session.play(alice, 0)


def test_seats_are_assigned_in_order():
    session = Session("s", created_at=0)
    alice = session.seat_human("alice")
    bot = session.seat_ai(Level.EASY, FixedStrategy())
    assert (alice.disc, bot.disc) == (1, 2)
    assert bot.kind is PlayerKind.AI and bot.token is None
    assert session.status is SessionStatus.PLAYING
    assert session.current_player is alice


def test_no_third_player():
    session = Session("s", created_at=0)
    session.seat_human("a")
    session.seat_human("b")
    with pytest.raises(SessionFullError):
        session.seat_human("c")


def test_tokens_identify_players():
    session = Session("s", created_at=0)
    alice, bob = session.seat_human("a"), session.seat_human("b")
    assert alice.token != bob.token
    assert session.player_for_token(bob.token) is bob
    with pytest.raises(InvalidTokenError):
        session.player_for_token("nope")


def test_winner_and_view():
    session = Session("s", created_at=0)
    alice, bob = session.seat_human("a"), session.seat_human("b")
    for column in (0, 6, 1, 6, 2, 6, 3):
        session.play(session.current_player, column)

    assert session.status is SessionStatus.WON
    assert session.winner is alice
    view = SessionView.of(session)
    assert view.winner_id == alice.id
    assert view.current_player_id is None
    assert view.board[-1] == [1, 1, 1, 1, 0, 0, 2]
    assert view.last_move.model_dump() == {"column": 3, "row": 5, "player_id": alice.id, "color": 1}
    assert [(c.column, c.row) for c in view.winning_cells] == [(0, 5), (1, 5), (2, 5), (3, 5)]
    assert [p.id for p in view.players] == [alice.id, bob.id]
