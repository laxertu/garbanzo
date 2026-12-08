from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response
from sse_starlette.sse import EventSourceResponse

from connect4_api.api.schemas import AddAiRequest, CreateSessionRequest, ErrorResponse, JoinRequest, MoveRequest
from connect4_api.events import Event, EventPublisher, EventType
from connect4_api.mods import REGISTRY
from connect4_api.service import GameService
from connect4_api.sessions import SessionStatus
from connect4_api.views import JoinedView, ModView, PlayerView, SessionSummary, SessionView


def get_service(request: Request) -> GameService:
    return request.app.state.service


def get_publisher(request: Request) -> EventPublisher:
    return request.app.state.publisher


Service = Annotated[GameService, Depends(get_service)]
Publisher = Annotated[EventPublisher, Depends(get_publisher)]
PlayerToken = Annotated[str, Header(alias="X-Player-Token", description="Token received when joining")]

router = APIRouter(
    prefix="/sessions",
    tags=["Sessions"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)


@router.post("", status_code=201)
async def create_session(body: CreateSessionRequest, service: Service) -> SessionView:
    """Creates an empty table. Then join it as a human, add AI players, or both: two AIs make an AI battle."""
    return SessionView.of(service.create(body.name, body.columns, body.rows, body.mods))


@router.get("")
async def list_sessions(service: Service, status: SessionStatus | None = None) -> list[SessionSummary]:
    return [SessionSummary.of(s) for s in service.list(status)]


@router.get("/{session_id}")
async def get_session(session_id: str, service: Service) -> SessionView:
    return SessionView.of(service.get(session_id))


@router.delete("/{session_id}", status_code=204)
async def delete_session(session_id: str, service: Service) -> Response:
    service.delete(session_id)
    return Response(status_code=204)


@router.post("/{session_id}/players", status_code=201)
async def join(session_id: str, body: JoinRequest, service: Service) -> JoinedView:
    """
    Takes a seat. Keep the returned token: moves require it in the ``X-Player-Token`` header.

    Remote bots play this way too: join, listen to the event stream, move when ``current_player_id`` is theirs.
    """
    player = service.join(session_id, body.name)
    return JoinedView(session_id=session_id, player=PlayerView.of(player, service.get(session_id)), token=player.token)


@router.post("/{session_id}/ai", status_code=201)
async def add_ai(session_id: str, body: AddAiRequest, service: Service) -> PlayerView:
    return PlayerView.of(service.add_ai(session_id, body.level), service.get(session_id))


@router.post("/{session_id}/moves", responses={403: {"model": ErrorResponse}})
async def move(session_id: str, body: MoveRequest, token: PlayerToken, service: Service) -> SessionView:
    """Drops a disc. If the opponent is an AI, its reply arrives on the event stream."""
    return SessionView.of(service.move(session_id, token, body.column))


@router.post("/{session_id}/abandon", responses={403: {"model": ErrorResponse}})
async def abandon(session_id: str, token: PlayerToken, service: Service) -> SessionView:
    """
    Gives up: the opponent wins. While still waiting for an opponent, the session is closed.
    """
    return SessionView.of(service.abandon(session_id, token))


@router.get("/{session_id}/events")
async def events(session_id: str, service: Service, publisher: Publisher) -> EventSourceResponse:
    """
    Server-sent events. Every event carries the full session state, like ``GET /sessions/{id}``.

    Types: ``snapshot`` (first event), ``player_joined``, ``move``, ``game_over``, ``session_closed`` (last event).
    """
    service.get(session_id)

    def snapshot() -> Event:
        return Event(EventType.SNAPSHOT, SessionView.of(service.get(session_id)).model_dump(mode="json"))

    return EventSourceResponse(publisher.subscribe(session_id, snapshot), ping=15)


mods_router = APIRouter(prefix="/mods", tags=["Mods"])


@mods_router.get("")
async def list_mods() -> list[ModView]:
    """Mods that can be passed to ``POST /sessions``."""
    return [ModView.of(mod) for mod in REGISTRY.values()]
