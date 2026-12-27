"""One error shape for every response: {"error": {"code", "message"}}."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.domain.errors import (
    AlreadyEnrolled,
    AuthError,
    BadCursor,
    CaseNotFound,
    ContactDetail,
    CopiedText,
    DatabaseUnavailable,
    DocumentNotFound,
    DocumentState,
    DomainError,
    DuplicateDocument,
    FileTooLarge,
    InvalidFilename,
    InvalidState,
    InvalidToken,
    NotEnrolled,
    NotificationNotFound,
    PhotoNotFound,
    PrecedentNotFound,
    RateLimited,
    ReportNotFound,
    SearchUnavailable,
    SecondFactorUnavailable,
    SignInUnavailable,
    StaleDraft,
    StorageUnavailable,
    SubmissionLimit,
    TooManyCodes,
    UnsupportedPhoto,
    UnsupportedType,
    UploadNotFound,
    WrongCode,
)

_DEFAULT_CODES = {400: "bad_request", 404: "not_found", 405: "method_not_allowed"}
_STATUS: dict[type[DomainError], int] = {
    BadCursor: 400,
    InvalidToken: 401,
    CaseNotFound: 404,
    PrecedentNotFound: 404,
    CopiedText: 422,
    ContactDetail: 422,
    ReportNotFound: 404,
    NotificationNotFound: 404,
    InvalidState: 409,
    StaleDraft: 409,
    UploadNotFound: 404,
    PhotoNotFound: 404,
    UnsupportedPhoto: 415,
    StorageUnavailable: 503,
    DocumentNotFound: 404,
    DocumentState: 409,
    DuplicateDocument: 409,
    FileTooLarge: 413,
    UnsupportedType: 415,
    InvalidFilename: 422,
    RateLimited: 429,
    TooManyCodes: 429,
    WrongCode: 422,
    AlreadyEnrolled: 409,
    NotEnrolled: 409,
    SecondFactorUnavailable: 503,
    SubmissionLimit: 429,
    SignInUnavailable: 503,
    DatabaseUnavailable: 503,
    SearchUnavailable: 503,
}  # every other AuthError is 403


def error_response(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status, headers)


async def _domain_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)
    status = _STATUS.get(type(exc), 403 if isinstance(exc, AuthError) else 500)
    headers = {}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if isinstance(exc, RateLimited):
        headers["Retry-After"] = str(exc.retry_after)
    return error_response(status, exc.code, exc.message, headers)


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)
    code = _DEFAULT_CODES.get(exc.status_code, "error")
    return error_response(exc.status_code, code, str(exc.detail), dict(exc.headers or {}))


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    if any(e["type"] == "json_invalid" for e in exc.errors()):
        return error_response(400, "bad_request", "malformed request body")
    fields = {
        ".".join(str(p) for p in e["loc"][1:]) or str(e["loc"][0]): e["msg"] for e in exc.errors()
    }
    error = {"code": "validation_failed", "message": "invalid request", "fields": fields}
    return JSONResponse({"error": error}, 422)


def install(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _domain_error)
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
