"""The three ASGI middlewares of the API, called directly with hand-made requests (no server, no client
library): what each does when the application below it misbehaves, and that none of them touches traffic
that is not HTTP. Everything here is SYNTHETIC."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import pytest
from starlette.types import Receive, Scope, Send

from eye_of_ra.interfaces import api_errors
from eye_of_ra.interfaces.api_errors import (
    ApiError,
    BodyLimitMiddleware,
    HostGuardMiddleware,
    RequestContextMiddleware,
    UnhandledErrorMiddleware,
)

Message = dict[str, Any]


def _scope(headers: list[tuple[bytes, bytes]] | None = None, kind: str = "http") -> dict[str, Any]:
    return {"type": kind, "method": "POST", "path": "/v1/ask", "headers": headers or [], "state": {}}


def _run(app: Any, scope: dict[str, Any], bodies: list[bytes] | None = None) -> list[Message]:
    """Call an ASGI application once and return what it sent."""
    sent: list[Message] = []
    pending = list(bodies or [b""])

    async def receive() -> Message:
        body = pending.pop(0) if pending else b""
        return {"type": "http.request", "body": body, "more_body": bool(pending)}

    async def send(message: Message) -> None:
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    return sent


def _response(sent: list[Message]) -> tuple[int, dict[str, str], dict[str, Any]]:
    start = next(message for message in sent if message["type"] == "http.response.start")
    body = b"".join(message.get("body", b"") for message in sent if message["type"] == "http.response.body")
    headers = {bytes(name).decode().lower(): bytes(value).decode() for name, value in start["headers"]}
    return int(start["status"]), headers, dict(json.loads(body))


async def _ok(scope: Scope, receive: Receive, send: Send) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"ok"})


def test_traffic_that_is_not_http_passes_through_untouched() -> None:
    seen: list[str] = []

    async def lifespan_app(scope: Scope, _receive: Receive, _send: Send) -> None:
        seen.append(scope["type"])

    for wrap in (
        RequestContextMiddleware,
        UnhandledErrorMiddleware,
        lambda app: BodyLimitMiddleware(app, max_bytes=1),
    ):
        assert _run(wrap(lifespan_app), _scope(kind="lifespan")) == []
    assert seen == ["lifespan", "lifespan", "lifespan"]


def test_the_context_middleware_adds_the_id_and_the_headers_once() -> None:
    scope = _scope()
    sent = _run(RequestContextMiddleware(_ok), scope)
    headers = {bytes(name).decode(): bytes(value).decode() for name, value in sent[0]["headers"]}
    assert headers["x-request-id"] == scope["state"]["request_id"] and len(headers["x-request-id"]) == 36
    assert headers["cache-control"] == "no-store" and headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in headers["content-security-policy"]

    async def caching(scope: Scope, receive: Receive, send: Send) -> None:
        own = [(b"Cache-Control", b"private, max-age=60"), (b"X-Frame-Options", b"SAMEORIGIN")]
        await send({"type": "http.response.start", "status": 200, "headers": own})
        await send({"type": "http.response.body", "body": b""})

    kept = _run(RequestContextMiddleware(caching), _scope())[0]["headers"]
    names = [bytes(name).decode().lower() for name, _value in kept]
    assert (
        names.count("cache-control") == 1 and names.count("x-frame-options") == 1
    )  # a response's own choice wins
    chosen = {bytes(name).decode().lower(): bytes(value).decode() for name, value in kept}
    assert chosen["cache-control"].startswith("private")


def test_an_unhandled_exception_becomes_the_500_of_the_contract(caplog: pytest.LogCaptureFixture) -> None:
    async def broken(_scope: Scope, _receive: Receive, _send: Send) -> None:
        raise RuntimeError("the visitor's question, quoted in an exception")

    scope = _scope()
    with caplog.at_level(logging.DEBUG):
        status, headers, body = _response(_run(UnhandledErrorMiddleware(broken), scope))
    assert (status, body["code"], body["detail"]) == (500, "internal_error", api_errors.INTERNAL_ERROR_DETAIL)
    assert body["request_id"] == scope["state"]["request_id"] == headers["x-request-id"]
    assert "RuntimeError" in caplog.text and body["request_id"] in caplog.text and "in broken" in caplog.text
    assert "question" not in caplog.text  # the message of the exception is not logged


def test_an_exception_after_the_response_started_is_logged_and_nothing_more_is_sent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def half(_scope: Scope, _receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise ValueError("too late")

    with caplog.at_level(logging.ERROR):
        sent = _run(UnhandledErrorMiddleware(half), _scope())
    assert [message["type"] for message in sent] == ["http.response.start"]
    assert "ValueError" in caplog.text and "too late" not in caplog.text


def test_a_contract_error_raised_where_no_handler_is_in_reach_keeps_its_code() -> None:
    async def refusing(_scope: Scope, _receive: Receive, _send: Send) -> None:
        raise ApiError(413, api_errors.REQUEST_TOO_LARGE, api_errors.REQUEST_TOO_LARGE_DETAIL)

    status, _headers, body = _response(_run(UnhandledErrorMiddleware(refusing), _scope()))
    assert (status, body["code"]) == (413, "request_too_large")

    async def refusing_late(_scope: Scope, _receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise ApiError(413, api_errors.REQUEST_TOO_LARGE, api_errors.REQUEST_TOO_LARGE_DETAIL)

    assert len(_run(UnhandledErrorMiddleware(refusing_late), _scope())) == 1


def test_the_body_limit_counts_what_arrives_and_does_not_trust_the_declared_length() -> None:
    async def reader(_scope: Scope, receive: Receive, send: Send) -> None:
        total = 0
        while True:
            message = await receive()
            total += len(message.get("body", b""))
            if not message.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": str(total).encode()})

    limited = BodyLimitMiddleware(reader, max_bytes=10)
    # a declared length above the limit: refused at once, the body is never read
    status, _headers, body = _response(_run(limited, _scope([(b"Content-Length", b"11")]), [b"x" * 11]))
    assert (status, body["code"]) == (413, "request_too_large")
    # within the limit, declared or not
    for headers in ([(b"content-length", b"10")], []):
        sent = _run(limited, _scope(headers), [b"12345", b"67890"])
        assert sent[0]["status"] == 200 and sent[1]["body"] == b"10"
    # a length that lies, is negative or is not a number: the bytes are counted as they arrive
    for declared in (b"1", b"-5", b"many", b""):
        guarded = UnhandledErrorMiddleware(limited)
        status, _headers, body = _response(
            _run(guarded, _scope([(b"content-length", declared)]), [b"x" * 6, b"y" * 6])
        )
        assert (status, body["code"]) == (413, "request_too_large"), declared


def test_the_last_resort_survives_its_own_failure(caplog: pytest.LogCaptureFixture) -> None:
    """A connection that breaks while the 500 is sent, or a 500 that cannot be built: logged by type, and
    nothing is passed on to the server (which would log the exception with its message)."""

    async def broken(_scope: Scope, _receive: Receive, _send: Send) -> None:
        raise RuntimeError("the visitor's question")

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def gone(_message: Any) -> None:
        raise OSError("connection reset by the visitor's address")

    with caplog.at_level(logging.ERROR):
        asyncio.run(UnhandledErrorMiddleware(broken)(_scope(), receive, gone))
    assert "could not send the 500 answer for RuntimeError" in caplog.text and "OSError" in caplog.text
    assert "question" not in caplog.text and "address" not in caplog.text

    def unbuildable(*_args: Any, **_kwargs: Any) -> Any:
        raise TypeError("an object the encoder cannot serialise")

    caplog.clear()
    sent: list[Any] = []

    async def collect(message: Any) -> None:
        sent.append(message)

    original = api_errors.error_response
    api_errors.error_response = unbuildable
    try:
        with caplog.at_level(logging.ERROR):
            asyncio.run(UnhandledErrorMiddleware(broken)(_scope(), receive, collect))
    finally:
        api_errors.error_response = original
    assert sent == [] and "could not send the 500 answer for RuntimeError" in caplog.text
    assert "TypeError" in caplog.text and "serialise" not in caplog.text


def test_the_logged_locations_are_the_innermost_few(caplog: pytest.LogCaptureFixture) -> None:
    def deep(level: int) -> None:
        if level == 0:
            raise ValueError("bottom")
        deep(level - 1)

    async def recursive(_scope: Scope, _receive: Receive, _send: Send) -> None:
        deep(200)

    with caplog.at_level(logging.ERROR):
        _response(_run(UnhandledErrorMiddleware(recursive), _scope()))
    messages = [record.getMessage() for record in caplog.records]
    (line,) = [message for message in messages if message.startswith("unhandled")]
    locations = line.split(" at ", 1)[1].split("; ")
    assert len(locations) == 8 and all(location.endswith(" in deep") for location in locations)
    assert len(line) < 2000 and "bottom" not in line


# ----- the host guard (Milestone 11) ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("host", "allowed"),
    [
        (b"127.0.0.1:8000", True),
        (b"localhost", True),
        (b"LOCALHOST:8000", True),
        (b"[::1]:8000", True),
        (b"evil.example", False),
        (b"evil.example:8000", False),
        (b"127.0.0.1.evil.example", False),
        (b"192.168.1.10:8000", False),
        (b"[::1", False),
        (b"", False),
        # T6 final review R-1: text after a loopback name made it count as that name
        (b"localhost:8000@evil.example", False),
        (b"[::1].evil.example", False),
        (b"localhost:8000, evil.example", False),
        (b"127.0.0.1:8000/evil", False),
        (b"localhost:800000", False),
    ],
)
def test_the_host_guard_answers_only_names_of_this_machine(host: bytes, allowed: bool) -> None:
    guard = HostGuardMiddleware(_ok, allowed_hosts=("127.0.0.1", "localhost", "::1"))
    sent = _run(guard, {**_scope([(b"host", host)] if host else []), "method": "GET"})
    if allowed:
        assert sent[0]["status"] == 200
    else:
        status, _headers, body = _response(sent)
        assert status == 400 and body["code"] == api_errors.INVALID_HOST
        assert body["detail"] == api_errors.INVALID_HOST_DETAIL
        assert not host or host.decode() not in json.dumps(body)  # the name sent is not echoed


def test_the_host_guard_needs_exactly_one_host_header() -> None:
    """T7 review F1: with two Host headers, two readers could take different ones (the operator routes read
    the first, a dictionary the last). One, and only one, is accepted."""
    guard = HostGuardMiddleware(_ok, allowed_hosts=("127.0.0.1", "guide.example.org"))
    for headers in (
        [(b"host", b"127.0.0.1"), (b"host", b"guide.example.org")],
        [(b"host", b"guide.example.org"), (b"host", b"127.0.0.1")],
        [(b"host", b"127.0.0.1"), (b"host", b"127.0.0.1")],
        [],
    ):
        status, _headers, body = _response(_run(guard, {**_scope(headers), "method": "GET"}))
        assert status == 400 and body["code"] == api_errors.INVALID_HOST, headers
    assert _run(guard, {**_scope([(b"host", b"127.0.0.1")]), "method": "GET"})[0]["status"] == 200


@pytest.mark.parametrize(
    ("method", "site", "refused"),
    [
        ("POST", b"cross-site", True),
        ("POST", b"Cross-Site", True),
        ("POST", b"same-origin", False),
        ("POST", b"same-site", True),  # another port of this machine is the same site to a browser
        ("POST", b"none", False),
        ("GET", b"cross-site", False),  # reading the page or the API from elsewhere sends nothing here
    ],
)
def test_the_host_guard_refuses_uploads_a_browser_marks_cross_site(
    method: str, site: bytes, refused: bool
) -> None:
    guard = HostGuardMiddleware(_ok, allowed_hosts=("127.0.0.1",))
    headers = [(b"host", b"127.0.0.1:8000"), (b"sec-fetch-site", site)]
    sent = _run(guard, {**_scope(headers), "method": method})
    if refused:
        status, _headers, body = _response(sent)
        assert status == 403 and body["code"] == api_errors.CROSS_SITE_REQUEST
    else:
        assert sent[0]["status"] == 200


def test_the_host_guard_lets_traffic_that_is_not_http_pass() -> None:
    seen: list[str] = []

    async def lifespan(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])

    _run(HostGuardMiddleware(lifespan, allowed_hosts=("127.0.0.1",)), _scope(kind="lifespan"))
    assert seen == ["lifespan"]
