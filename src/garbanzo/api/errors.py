from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from garbanzo.domain import errors

STATUS_CODES: dict[type[errors.GarbanzoError], int] = {
    errors.SessionNotFoundError: 404,
    errors.InvalidTokenError: 403,
    errors.InvalidColumnError: 422,
    errors.ColumnFullError: 409,
    errors.NotYourTurnError: 409,
    errors.GameOverError: 409,
    errors.GameNotStartedError: 409,
    errors.SessionFullError: 409,
    errors.TooManySessionsError: 503,
    errors.UnknownModError: 422,
}


async def _handle(_: Request, exc: errors.GarbanzoError) -> JSONResponse:
    return JSONResponse(
        status_code=STATUS_CODES.get(type(exc), 400),
        content={"error": type(exc).__name__, "message": str(exc)},
    )


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(errors.GarbanzoError, _handle)
