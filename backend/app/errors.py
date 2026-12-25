"""What an error is, beside its words.

Every error answers ``{"detail": "<the words, as they always were>"}``. Beside
that it carries a ``code``, so that a caller that is not a person need not read
prose: see docs/celeste-contract.md. The codes are Céleste's, the same in every
app of the household.
"""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

# These are all there are. ``sealed`` is in the contract and never comes from
# here: Nesto's documents are Sekura's, and no token reaches them.
CODES = frozenset({"forbidden_read", "forbidden_change", "not_found", "conflict", "busy", "upstream", "invalid"})
_BY_STATUS = {400: "invalid", 404: "not_found", 409: "conflict", 422: "invalid", 429: "busy", 502: "upstream",
              504: "upstream"}
BUSY = 429


def code_of(status: int, method: str) -> str | None:
    """The code of an answer, by its status. A refusal is one of reading or of
    changing, by what was asked. None where no code says what happened (401, 413, 500)."""
    if status == 403:
        return "forbidden_read" if method in ("GET", "HEAD") else "forbidden_change"
    return _BY_STATUS.get(status)


def body(detail, status: int, method: str) -> dict:
    """What an error answers with: the words as they always were, and the code when there is one."""
    code = code_of(status, method)
    return {"detail": detail, **({"code": code} if code else {})}


def install(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        if exc.status_code in (204, 304):
            return Response(status_code=exc.status_code, headers=exc.headers)
        return JSONResponse(body(exc.detail, exc.status_code, request.method), status_code=exc.status_code,
                            headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, exc: RequestValidationError):
        return JSONResponse(body(jsonable_encoder(exc.errors()), 422, request.method), status_code=422)

    @app.exception_handler(OperationalError)
    async def _database(request: Request, exc: OperationalError):
        # SQLite lets one writer in at a time and waits five seconds for its turn
        if "locked" in str(exc.orig).lower() or "busy" in str(exc.orig).lower():
            return JSONResponse(
                body("Nesto is busy. Nothing was changed; try again in a moment.", BUSY, request.method),
                status_code=BUSY)
        raise exc
