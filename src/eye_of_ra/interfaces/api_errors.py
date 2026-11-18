"""Error contract and request guards of the v1 HTTP API.

Every error has one shape (``ErrorResponse``): a stable ``code`` for clients, a ``detail`` written for a
person, and the ``request_id`` that also appears in the ``X-Request-ID`` header and in the server log. A
detail is one of the fixed sentences of this package: it never contains a file path, a stack trace, the text
of an exception or of the framework, or anything the client sent.

Plain ASGI middlewares wrap the application. From the outside in: one gives each request an id, completes
the response headers (security headers, and ``no-store`` for responses that do not set their own caching) and
logs one line per request (route, status, code, duration; nothing the client sent); under ``serve`` one
refuses a ``Host`` that does not name this machine and cross-site uploads (Milestone 11); one turns any
exception that nothing handled into the 500 of the contract and logs where it happened, without its message;
the admission of uploads (``admission.py``); one refuses a request body larger than the documented limit
before it is parsed or stored.
"""

from __future__ import annotations

import logging
import re
import time
import traceback
import uuid
from collections.abc import Callable, Collection, Mapping
from typing import Any, Final

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from eye_of_ra.interfaces.service_logging import display_path

logger = logging.getLogger("eye_of_ra.api")
request_logger = logging.getLogger("eye_of_ra.requests")
"""One line per request (NFR-7), apart from the application's events so that it can be filtered."""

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
# Milestone 11 (contract 1.1.0, additions): admission, deadlines, pixel format and the host guard.
OVERLOADED: Final = "overloaded"
PROCESSING_TIMEOUT: Final = "processing_timeout"
REQUEST_TIMEOUT: Final = "request_timeout"
UNSUPPORTED_PIXEL_FORMAT: Final = "unsupported_pixel_format"
INVALID_HOST: Final = "invalid_host"
CROSS_SITE_REQUEST: Final = "cross_site_request"
# Partner portal (tourism product T5, contract 1.4.0): the development identity and tenant isolation.
UNAUTHENTICATED: Final = "unauthenticated"
FORBIDDEN: Final = "forbidden"
ORGANISATION_SUSPENDED: Final = "organisation_suspended"
CONFLICT: Final = "conflict"
RATE_LIMITED: Final = "rate_limited"
PORTAL_UNAVAILABLE: Final = "portal_unavailable"
# Guest guides (tourism product T6, contract 1.5.0): a guide that exists but is not shown now.
GUIDE_UNAVAILABLE: Final = "guide_unavailable"
# Readiness (tourism product T7, contract 1.6.0): a part the service needs is unavailable.
NOT_READY: Final = "not_ready"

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
LOCALE_DETAIL: Final = "The locale must be one of en, fr, es and ar."
OVERLOADED_DETAIL: Final = "The service is busy with other photographs. Try again in a few seconds."
PROCESSING_TIMEOUT_DETAIL: Final = (
    "The photograph could not be processed in the time allowed. Try again in a few seconds."
)
REQUEST_TIMEOUT_DETAIL: Final = "The request body did not arrive in the time allowed."
INVALID_HOST_DETAIL: Final = "This service answers only requests addressed to this machine."
CROSS_SITE_DETAIL: Final = "Photographs and changes can be sent only from the pages of this service."
UNAUTHENTICATED_DETAIL: Final = "A valid development sign-in is required."
FORBIDDEN_DETAIL: Final = "Your role in this organisation does not allow this."
ORGANISATION_SUSPENDED_DETAIL: Final = "This organisation is suspended."
RATE_LIMITED_DETAIL: Final = "Too many requests. Try again in a minute."
PORTAL_UNAVAILABLE_DETAIL: Final = "The partner portal is not available right now."
GUIDE_UNAVAILABLE_DETAIL: Final = "This guide is not available at the moment."
NOT_READY_DETAIL: Final = "A part this service needs is unavailable; the service log says which and why."
CONFLICT_DETAILS: Final = {
    "edited_since": "Someone changed this since you opened it. Reload it and try again.",
    "last_admin": "An organisation needs at least one administrator.",
    "slug_taken": "This organisation already has a link with this slug.",
    "limit_reached": "This organisation has reached the limit for this kind of item.",
    "already_member": "This person is already a member of this organisation; nothing was changed.",
    "no_itinerary": "A guide can be approved only for a link that opens an itinerary.",
    "not_approved": "This guide was never approved, so there is nothing to withdraw.",
    "not_in_preview": "This guide is not in the local preview, so it has no QR code now.",
    "guide_exists": "This link has a guest guide: only an administrator can delete it.",
}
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

    def __init__(
        self,
        status_code: int,
        code: str,
        detail: str,
        *,
        retry_after: int | None = None,
        errors: list[FieldErrorOut] | None = None,
        bearer_challenge: bool = False,
    ) -> None:
        super().__init__(status_code=status_code, detail=detail)
        self.code = code
        self.retry_after = retry_after
        """Seconds for the ``Retry-After`` header of a 503 or a 429 (Milestone 11, T5)."""
        self.errors = errors
        """Field problems, by field name and a fixed rule: never the submitted value (T5)."""
        self.bearer_challenge = bearer_challenge
        """A 401 of the partner portal says which scheme it expects (``WWW-Authenticate: Bearer``)."""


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
    status.HTTP_408_REQUEST_TIMEOUT: _documented(
        "The request body did not arrive in the time allowed (`request_timeout`)."
    ),
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: _documented(
        "The image is of a type that is not accepted (`unsupported_image_type`), or its pixel format is not "
        "(`unsupported_pixel_format`: 16-bit greyscale)."
    ),
    status.HTTP_503_SERVICE_UNAVAILABLE: _documented(
        "The recognition pipeline is not available (`pipeline_unavailable`); the service is processing as "
        "many photographs as it admits (`overloaded`, sent before the body is read, with `Retry-After`); or "
        "the photograph could not be processed in the time allowed (`processing_timeout`, with "
        "`Retry-After`)."
    ),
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
    retry_after: int | None = None,
    bearer_challenge: bool = False,
) -> JSONResponse:
    request_id = request_id_of(scope)
    scope.setdefault("state", {})["error_code"] = code  # for the request log line
    body = ErrorResponse(code=code, detail=detail, request_id=request_id, errors=errors or [])
    headers = {REQUEST_ID_HEADER: request_id, "Cache-Control": "no-store"}
    if allow:
        headers["Allow"] = allow
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    if bearer_challenge:
        headers["WWW-Authenticate"] = 'Bearer realm="eye-of-ra-portal-dev"'
    return JSONResponse(body.model_dump(), status_code=status_code, headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return error_response(
            request.scope,
            exc.status_code,
            exc.code,
            str(exc.detail),
            errors=exc.errors,
            retry_after=exc.retry_after,
            bearer_challenge=exc.bearer_challenge,
        )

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
                location=_location(error),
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


_DECLARED_NAME: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,63}")


def _location(error: Mapping[str, Any]) -> str:
    """Where a validation error is, in the application's own words only: the name of a field the client added
    (``extra_forbidden``) is dropped, and any other part that is not a declared name or a list index is shown
    as ``?`` (tourism product T5, review finding L1: no detail carries client input)."""
    parts = list(error.get("loc", ()))
    if error.get("type") == "extra_forbidden" and len(parts) > 1:
        parts = parts[:-1]
    return ".".join(
        str(part) if isinstance(part, int) or _DECLARED_NAME.fullmatch(str(part)) else "?" for part in parts
    )


def routed_path(scope: Scope) -> str:
    """The path the router matches: the request's path without the root path the service may be mounted
    under. A check by path prefix uses it, so that a root path cannot carry a request past the check while the
    router still reaches the route (tourism product T5, post-fix review N6)."""
    path = str(scope.get("path", ""))
    root = str(scope.get("root_path", ""))
    if root and path.startswith(root) and (len(path) == len(root) or path[len(root)] == "/"):
        return path[len(root) :]
    return path


UNDECLARED_ROUTE: Final = "-"
"""The route of a request whose path is not one the application declares (logs and metrics)."""


def declared_route(scope: Scope) -> str:
    """The route of a request as the application declares it, never a path the client chose: the template of
    the route that handled it or, for a request refused before routing (overload, body limit, host guard),
    the template without parameters its path equals exactly; ``-`` for any other path (Milestone 11)."""
    path = getattr(scope.get("route"), "path", None)
    if isinstance(path, str) and path:
        return path
    sent = scope.get("path")
    for route in getattr(scope.get("app"), "routes", ()):
        if isinstance(route, Route) and route.path == sent and "{" not in route.path:
            return route.path
    return UNDECLARED_ROUTE


class RequestContextMiddleware:
    """Gives every HTTP request an id and completes the response headers: the id, the security headers, and
    ``Cache-Control: no-store`` unless the response chose its own caching (results describe a private
    photograph). Logs one line per request when it ends (NFR-7): method, the route as declared (never the
    path the client sent), status, error code, decision and duration. No client address, header, query,
    file name or question. ``observe`` receives the same route, status and code (the service's metrics)."""

    def __init__(
        self,
        app: ASGIApp,
        observe: Callable[[str, int, str | None], None] | None = None,
        extra_headers: tuple[tuple[str, str], ...] = (),
    ) -> None:
        self._app = app
        self._observe = observe
        # headers of the deployment profile (tourism product T7: HSTS in production only)
        self._extra = extra_headers

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request_id = request_id_of(scope)
        started = time.perf_counter()
        status_code = 0

        async def send_with_headers(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = [(bytes(name), bytes(value)) for name, value in message.get("headers", [])]
                present = {name.lower() for name, _value in headers}
                additions = [(REQUEST_ID_HEADER, request_id), *SECURITY_HEADERS, *self._extra]
                if b"cache-control" not in present:
                    additions.append(("Cache-Control", "no-store"))
                for name, value in additions:
                    if name.lower().encode("ascii") not in present:
                        headers.append((name.lower().encode("ascii"), value.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self._app(scope, receive, send_with_headers)
        finally:
            state = scope.get("state", {})
            declared = declared_route(scope)
            if self._observe is not None:
                self._observe(declared, status_code, state.get("error_code"))
            request_logger.info(
                "request",
                extra={
                    "request_id": request_id,
                    "method": _logged_method(scope.get("method", "")),
                    "route": declared,
                    "status": status_code or None,
                    "code": state.get("error_code"),
                    "decision": state.get("decision"),
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )


class HostGuardMiddleware:
    """Refuses a request whose ``Host`` header does not name this machine (400 ``invalid_host``): a page
    that rebinds its own domain name to 127.0.0.1 still sends that name. Refuses an upload, or a change to the
    partner portal (POST, PUT, PATCH, DELETE), that a browser marks as coming from another site or another
    origin of this machine (403 ``cross_site_request``), so no other page can make a visitor's browser send
    photographs or changes here. Installed by ``serve`` with the loopback names; CORS stays off."""

    def __init__(self, app: ASGIApp, allowed_hosts: Collection[str]) -> None:
        self._app = app
        self._allowed = frozenset(host.lower().strip("[]") for host in allowed_hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        raw = [(bytes(name).lower(), bytes(value)) for name, value in scope.get("headers", [])]
        headers = dict(raw)
        # exactly one Host header: two could be read differently by two readers (T7 review F1)
        hosts = [value for name, value in raw if name == b"host"]
        if len(hosts) != 1 or host_name(hosts[0]) not in self._allowed:
            response = error_response(scope, status.HTTP_400_BAD_REQUEST, INVALID_HOST, INVALID_HOST_DETAIL)
            await response(scope, receive, send)
            return
        site = headers.get(b"sec-fetch-site", b"").lower()
        elsewhere = site not in _UPLOAD_SITES or not _same_origin(headers)
        if scope.get("method") in _UNSAFE_METHODS and elsewhere:
            response = error_response(scope, status.HTTP_403_FORBIDDEN, CROSS_SITE_REQUEST, CROSS_SITE_DETAIL)
            await response(scope, receive, send)
            return
        await self._app(scope, receive, send)


_UNSAFE_METHODS: Final = frozenset({"POST", "PUT", "PATCH", "DELETE"})
"""Requests that change something: uploads, and the partner portal's changes (tourism product T5)."""
_UPLOAD_SITES: Final = frozenset({b"", b"same-origin", b"none"})
"""An upload or a change may come from the page of this service (``same-origin``), from no page (``none``,
or no header: a script). ``same-site`` is refused too: another port of this machine is the same site to a
browser."""
_LOGGED_METHODS: Final = frozenset({"GET", "HEAD", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"})


def _same_origin(headers: Mapping[bytes, bytes]) -> bool:
    """No ``Origin`` header (a script, or a same-origin request of an older browser), or one that names this
    request's own ``Host``. A browser sends ``Origin`` with every change it is made to send to another origin,
    even one too old to send ``Sec-Fetch-Site``; ``null`` (a sandboxed or local page) is another origin
    (T5 final security review)."""
    origin = headers.get(b"origin")
    if origin is None:
        return True
    scheme, separator, authority = origin.decode("latin-1").strip().lower().partition("://")
    host = headers.get(b"host", b"").decode("latin-1").strip().lower()
    return bool(separator) and scheme in {"http", "https"} and bool(authority) and authority == host


def _logged_method(method: str) -> str:
    """A client may send any token as its method: only the standard ones are written to the log."""
    return method if method in _LOGGED_METHODS else "other"


_HOST_HEADER: Final = re.compile(r"(?:\[(?P<address>[0-9a-f:.]+)\]|(?P<name>[a-z0-9.-]+))(?::[0-9]{1,5})?")
"""A whole ``Host`` header: one name, or one bracketed IPv6 address, with an optional port."""


def host_name(value: bytes) -> str:
    """The name in a ``Host`` header, lowercased, without the port; ``[::1]:8000`` gives ``::1``. A header
    that is anything more than one name or bracketed address and a port gives no name, and is refused (T6
    final review R-1: ``localhost:8000@evil.example`` or ``[::1].evil.example`` once gave a loopback name)."""
    found = _HOST_HEADER.fullmatch(value.decode("latin-1").strip().lower())
    if found is None:
        return ""
    return found["address"] or found["name"]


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
    beyond the limit is parsed, buffered or stored. With ``path_prefix``, only requests under that prefix are
    limited (the partner portal's small JSON bodies, tourism product T5)."""

    def __init__(self, app: ASGIApp, max_bytes: int, path_prefix: str | None = None) -> None:
        self._app = app
        self._max_bytes = max_bytes
        self._prefix = path_prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or (self._prefix and not routed_path(scope).startswith(self._prefix)):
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
