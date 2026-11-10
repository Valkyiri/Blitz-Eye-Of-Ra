"""Error contract and request guards of the v1 HTTP API.

Every error has one shape (``ErrorResponse``): a stable ``code`` for clients, a ``detail`` written for a
person, and the ``request_id`` that also appears in the ``X-Request-ID`` header and in the server log. A
detail is one of the fixed sentences of this package: it never contains a file path, a stack trace, the text
of an exception or of the framework, or anything the client sent.

Three plain ASGI middlewares wrap the application. From the outside in: one gives each request an id and
completes the response headers (security headers, and ``no-store`` for responses that do not set their own
caching); one turns any exception that nothing handled into the 500 of the contract and logs where it
happened, without its message; one refuses a request body larger than the documented limit before it is
parsed or stored.
"""

from __future__ import annotations

import logging
import traceback
import uuid
from typing import Any, Final

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from eye_of_ra.interfaces.service_logging import display_path

logger = logging.getLogger("eye_of_ra.api")

REQUEST_ID_HEADER: Final = "X-Request-ID"
_LOGGED_FRAMES: Final = 8
MULTIPART_OVERHEAD_BYTES: Final = 64 * 1024
"""Room for the multipart framing and the question next to the image in one request body."""

# Error codes of the v1 contract. A client branches on these, never on the wording of ``detail``.
INVALID_REQUEST: Final = "invalid_request"
MALFORMED_REQUEST: Final = "malformed_request"
REQUEST_TOO_LARGE: Final = "request_too_large"
INVALID_IMAGE: Final = "invalid_image"
IMAGE_TOO_LARGE: Final = "image_too_large"
IMAGE_TOO_MANY_PIXELS: Final = "image_too_many_pixels"
UNSUPPORTED_IMAGE_TYPE: Final = "unsupported_image_type"
INVALID_QUESTION: Final = "invalid_question"
LANDMARK_NOT_FOUND: Final = "landmark_not_found"
EVIDENCE_IMAGE_NOT_FOUND: Final = "evidence_image_not_found"
NOT_FOUND: Final = "not_found"
METHOD_NOT_ALLOWED: Final = "method_not_allowed"
PIPELINE_UNAVAILABLE: Final = "pipeline_unavailable"
INTERNAL_ERROR: Final = "internal_error"
HTTP_ERROR: Final = "http_error"

PIPELINE_UNAVAILABLE_DETAIL: Final = (
    "The recognition pipeline is not available on this server: its slice artifacts (manifest, gallery index, "
    "text corpus or calibration) are missing or unusable. The reason is in the server log."
)
INTERNAL_ERROR_DETAIL: Final = "The request could not be completed because of an internal error."
REQUEST_TOO_LARGE_DETAIL: Final = "The request body is larger than this service accepts."
MALFORMED_REQUEST_DETAIL: Final = (
    "The request body could not be read as multipart form data, or one of its parts is too large."
)
DUPLICATE_PARTS_DETAIL: Final = "Send one image and at most one question in a request."
_HTTP_ERRORS: Final = {
    status.HTTP_400_BAD_REQUEST: (MALFORMED_REQUEST, MALFORMED_REQUEST_DETAIL),
    status.HTTP_404_NOT_FOUND: (NOT_FOUND, "There is nothing at this address."),
    status.HTTP_405_METHOD_NOT_ALLOWED: (METHOD_NOT_ALLOWED, "This method is not allowed at this address."),
}
_HTTP_ERROR_FALLBACK: Final = (HTTP_ERROR, "The request could not be handled.")
# What a validation problem is called in a response. The framework's own wording names implementation types.
_VALIDATION_PHRASES: Final = {
    "missing": "this field is required",
    "string_pattern_mismatch": "the value does not have the required form",
}
_VALIDATION_FALLBACK: Final = "the value is not valid"
_CONTENT_SECURITY_POLICY: Final = "; ".join(
    (
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' blob: data:",
        "connect-src 'self'",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors 'none'",
    )
)
SECURITY_HEADERS: Final = (
    ("Content-Security-Policy", _CONTENT_SECURITY_POLICY),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
)


class FieldErrorOut(BaseModel):
    """One problem with one part of a request. The submitted value is never echoed."""

    location: str
    message: str
    type: str


class ErrorResponse(BaseModel):
    """The body of every error response of the v1 API."""

    code: str
    detail: str
    request_id: str
    errors: list[FieldErrorOut] = Field(default_factory=list)


class ApiError(HTTPException):
    """An error with a contract code. A subclass of ``HTTPException`` so that FastAPI lets it pass when it
    is raised while a request body is being read."""

    def __init__(self, status_code: int, code: str, detail: str) -> None:
        super().__init__(status_code=status_code, detail=detail)
        self.code = code


def _documented(description: str) -> dict[str, Any]:
    return {"model": ErrorResponse, "description": description}


GENERAL_ERROR_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: _documented(
        "The request failed inside the service (`internal_error`). Nothing about the failure is sent."
    ),
}
"""Documented on every operation. The other answers any address can give are described once, in the
description of the API: 404 `not_found`, 405 `method_not_allowed` and 413 `request_too_large`."""
PIPELINE_ERROR_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    status.HTTP_503_SERVICE_UNAVAILABLE: _documented(
        "The recognition pipeline is not available (`pipeline_unavailable`)."
    ),
}
_UPLOAD_ERROR_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    status.HTTP_400_BAD_REQUEST: _documented(
        "The upload is not a readable image (`invalid_image`), or the body is not readable multipart form "
        "data (`malformed_request`)."
    ),
    status.HTTP_413_CONTENT_TOO_LARGE: _documented(
        "The image has too many bytes or pixels (`image_too_large`, `image_too_many_pixels`), or the whole "
        "request body is above the limit (`request_too_large`)."
    ),
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: _documented(
        "The image is of a type that is not accepted (`unsupported_image_type`)."
    ),
    **PIPELINE_ERROR_RESPONSES,
}
IDENTIFY_ERROR_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    **_UPLOAD_ERROR_RESPONSES,
    status.HTTP_422_UNPROCESSABLE_CONTENT: _documented(
        "The request is not valid: the image is missing, or the image or a question part is sent more "
        "than once (`invalid_request`). A single question part is ignored."
    ),
}
ASK_ERROR_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    **_UPLOAD_ERROR_RESPONSES,
    status.HTTP_422_UNPROCESSABLE_CONTENT: _documented(
        "The request is not valid: the image is missing, or a part is sent more than once "
        "(`invalid_request`); or the question is longer than the limit (`invalid_question`)."
    ),
}


def request_id_of(scope: Scope) -> str:
    """The id of the request, created on first use (the middleware creates it for every HTTP request)."""
    state = scope.setdefault("state", {})
    if "request_id" not in state:
        state["request_id"] = str(uuid.uuid4())
    return str(state["request_id"])


def error_response(
    scope: Scope,
    status_code: int,
    code: str,
    detail: str,
    *,
    errors: list[FieldErrorOut] | None = None,
    allow: str | None = None,
) -> JSONResponse:
    request_id = request_id_of(scope)
    body = ErrorResponse(code=code, detail=detail, request_id=request_id, errors=errors or [])
    headers = {REQUEST_ID_HEADER: request_id, "Cache-Control": "no-store"}
    if allow:
        headers["Allow"] = allow
    return JSONResponse(body.model_dump(), status_code=status_code, headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return error_response(request.scope, exc.status_code, exc.code, str(exc.detail))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        # The framework's own sentence is not passed on: each status has one of ours.
        code, detail = _HTTP_ERRORS.get(exc.status_code, _HTTP_ERROR_FALLBACK)
        allow = (
            (exc.headers or {}).get("Allow")
            if exc.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
            else None
        )
        return error_response(request.scope, exc.status_code, code, detail, allow=allow)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            FieldErrorOut(
                location=".".join(str(part) for part in error.get("loc", ())),
                message=_VALIDATION_PHRASES.get(str(error.get("type", "")), _VALIDATION_FALLBACK),
                type=str(error.get("type", "")),
            )
            for error in exc.errors()
        ]
        first = f": {errors[0].message} ({errors[0].location})" if errors else ""
        return error_response(
            request.scope,
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            INVALID_REQUEST,
            f"The request is not valid{first}.",
            errors=errors,
        )


class RequestContextMiddleware:
    """Gives every HTTP request an id and completes the response headers: the id, the security headers, and
    ``Cache-Control: no-store`` unless the response chose its own caching (results describe a private
    photograph)."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request_id = request_id_of(scope)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [(bytes(name), bytes(value)) for name, value in message.get("headers", [])]
                present = {name.lower() for name, _value in headers}
                additions = [(REQUEST_ID_HEADER, request_id), *SECURITY_HEADERS]
                if b"cache-control" not in present:
                    additions.append(("Cache-Control", "no-store"))
                for name, value in additions:
                    if name.lower().encode("ascii") not in present:
                        headers.append((name.lower().encode("ascii"), value.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        await self._app(scope, receive, send_with_headers)


class UnhandledErrorMiddleware:
    """The last resort for an exception nothing else handled: the client gets the fixed 500 of the contract
    with the headers of every other response, and the log gets the type of the exception, the request id and
    where it happened (file, line and function; no source text). The exception's message is never logged or
    sent, because it may quote what the client sent, and the exception is not passed on to the server, which
    would log it."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self._app(scope, receive, tracking_send)
        except ApiError as exc:  # raised where no handler of the application was in reach
            if not started:
                await _send_last_resort(
                    scope, receive, send, exc.status_code, exc.code, str(exc.detail), type(exc).__name__
                )
        except Exception as exc:
            # Where it happened, without the message and without the source lines: the innermost frames,
            # never more than a handful (a deep recursion would otherwise fill one line with thousands).
            shown = traceback.extract_tb(exc.__traceback__)[-_LOGGED_FRAMES:]
            locations = "; ".join(
                f"{display_path(frame.filename)}:{frame.lineno} in {frame.name}" for frame in shown
            )
            logger.error(
                "unhandled %s (request %s) at %s",
                type(exc).__name__,
                request_id_of(scope),
                locations,
                extra={"request_id": request_id_of(scope), "cause": type(exc).__name__, "status": 500},
            )
            if not started:
                await _send_last_resort(
                    scope,
                    receive,
                    send,
                    status.HTTP_500_INTERNAL_SERVER_ERROR,
                    INTERNAL_ERROR,
                    INTERNAL_ERROR_DETAIL,
                    type(exc).__name__,
                )


async def _send_last_resort(
    scope: Scope, receive: Receive, send: Send, status_code: int, code: str, detail: str, cause: str
) -> None:
    """Send the error of the contract, and if even that fails (the connection is gone, or the response
    cannot be built), log the type of the failure and stop: nothing is passed on to the server."""
    try:
        response = error_response(scope, status_code, code, detail)
        await response(scope, receive, send)
    except Exception as failure:
        logger.error(
            "could not send the %s answer for %s (request %s): %s",
            status_code,
            cause,
            request_id_of(scope),
            type(failure).__name__,
        )


class BodyLimitMiddleware:
    """Refuses request bodies above ``max_bytes`` with HTTP 413: at once when ``Content-Length`` says so,
    otherwise as soon as the bytes received exceed the limit (a body without a declared length). Nothing
    beyond the limit is parsed, buffered or stored."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        declared = _content_length(scope)
        if declared is not None and declared > self._max_bytes:
            response = error_response(
                scope, status.HTTP_413_CONTENT_TOO_LARGE, REQUEST_TOO_LARGE, REQUEST_TOO_LARGE_DETAIL
            )
            await response(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self._max_bytes:
                    raise ApiError(
                        status.HTTP_413_CONTENT_TOO_LARGE, REQUEST_TOO_LARGE, REQUEST_TOO_LARGE_DETAIL
                    )
            return message

        await self._app(scope, limited_receive, send)


def _content_length(scope: Scope) -> int | None:
    for name, value in scope.get("headers", []):
        if bytes(name).lower() == b"content-length":
            try:
                return int(bytes(value).decode("ascii"))
            except ValueError:
                return None
    return None
