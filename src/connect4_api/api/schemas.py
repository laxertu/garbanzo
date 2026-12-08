from pydantic import BaseModel, Field

from connect4_api.ai import Level
from connect4_api.domain.board import MIN_SIZE

MAX_REQUESTED_SIZE = 15


class CreateSessionRequest(BaseModel):
    name: str = Field("Untitled", min_length=1, max_length=40)
    columns: int = Field(7, ge=MIN_SIZE, le=MAX_REQUESTED_SIZE)
    rows: int = Field(6, ge=MIN_SIZE, le=MAX_REQUESTED_SIZE)
    mods: list[str] | None = Field(None, description="Mods to play with, see GET /mods. Omitted: the server default, classic unless configured.")


class JoinRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class AddAiRequest(BaseModel):
    level: Level = Level.MEDIUM


class MoveRequest(BaseModel):
    column: int = Field(ge=0)


class ErrorResponse(BaseModel):
    error: str
    message: str
