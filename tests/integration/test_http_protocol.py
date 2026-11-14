"""The HTTP protocol of ``serve`` (Milestone 11, D-038): a connection that does not complete the headers of
its next request in time is closed, so idle or half-sent connections cannot hold every connection the
server takes. Found by the independent review of Milestone 11. A real uvicorn server on an ephemeral
loopback port; the application is a SYNTHETIC one-route stand-in."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from starlette.types import Receive, Scope, Send

from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces.http_protocol import HEADER_SECONDS, HeaderDeadlineH11Protocol
from tests import fakes
from tests.api_world import build_world, image_part

pytestmark = pytest.mark.integration
DEADLINE = 0.6
CAP = 4


class QuickDeadline(HeaderDeadlineH11Protocol):
    header_seconds = DEADLINE


async def health(scope: Scope, receive: Receive, send: Send) -> None:
    if scope["type"] != "http":
        return
    headers = [(b"content-type", b"text/plain"), (b"content-length", b"2")]
    await send({"type": "http.response.start", "status": 200, "headers": headers})
    await send({"type": "http.response.body", "body": b"ok"})


@pytest.fixture
def port() -> Iterator[int]:
    config = uvicorn.Config(
        health,
        host="127.0.0.1",
        port=0,
        http=QuickDeadline,
        limit_concurrency=CAP,
        log_config=None,
        access_log=False,
        ws="none",
        lifespan="off",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started
    yield int(server.servers[0].sockets[0].getsockname()[1])
    server.should_exit = True
    thread.join(timeout=10)


def _get(port: int) -> int:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as connection:
        connection.sendall(b"GET /v1/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        answer = connection.recv(1024)
    return int(answer.split(b" ", 2)[1])


def _closed(connection: socket.socket) -> bool:
    connection.settimeout(2)
    try:
        return connection.recv(1024) == b""
    except (ConnectionResetError, ConnectionAbortedError):
        return True


def test_idle_and_half_sent_connections_are_closed_and_cannot_hold_the_server(port: int) -> None:
    holders = [socket.create_connection(("127.0.0.1", port)) for _ in range(CAP)]
    for holder in holders[: CAP // 2]:
        holder.sendall(b"GET /v1/health HTTP/1.1\r\nHost: 127.0.0.1\r\n")  # headers never completed
    time.sleep(0.1)
    assert _get(port) == 503  # every connection the server takes is held
    time.sleep(DEADLINE + 0.3)
    assert all(_closed(holder) for holder in holders)  # idle and half-sent alike
    assert _get(port) == 200
    for holder in holders:
        holder.close()


def test_a_kept_alive_connection_has_the_same_deadline_for_its_next_request(port: int) -> None:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as connection:
        connection.sendall(b"GET /v1/health HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        first = b""
        while not first.endswith(b"\r\n\r\nok"):  # the whole first response, body included
            received = connection.recv(1024)
            assert received, "the connection closed before the first response"
            first += received
        assert b"200" in first.split(b"\r\n", 1)[0]
        connection.sendall(b"GET /v1/health HTTP/1.1\r\nHost: 127.0.0.1\r\n")  # the next one, half sent
        started = time.monotonic()
        assert _closed(connection)
        assert time.monotonic() - started < DEADLINE + 1.0


def test_the_deadline_of_serve_is_ten_seconds() -> None:
    assert HeaderDeadlineH11Protocol.header_seconds == HEADER_SECONDS == 10.0


def test_a_request_in_progress_finishes_when_the_server_stops_gracefully(
    tmp_path: Path, registry: LandmarkRegistry
) -> None:
    """``serve`` hands uvicorn ``timeout_graceful_shutdown``: on Ctrl+C or SIGTERM the server stops accepting
    connections and lets the requests in progress finish. Here a slow upload is in its processing slot when
    the server is told to stop; it is answered, then the server ends and accepts nothing more."""
    world = build_world(tmp_path, registry)
    real = world.pipeline.answer
    recognising = threading.Event()

    def slow(*args: Any, **kwargs: Any) -> Any:
        recognising.set()
        time.sleep(0.8)
        return real(*args, **kwargs)

    world.pipeline.answer = slow  # type: ignore[method-assign]
    config = uvicorn.Config(
        world.client.app,
        host="127.0.0.1",
        port=0,
        http=HeaderDeadlineH11Protocol,
        log_config=None,
        access_log=False,
        ws="none",
        lifespan="off",
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    base = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    answered: list[int] = []

    def upload() -> None:
        files = image_part(fakes.landmark_jpeg("lm_great_sphinx", 3))
        answered.append(httpx.post(f"{base}/v1/identify", files=files, timeout=15).status_code)

    admission = world.client.app.state.admission  # type: ignore[attr-defined]
    client = threading.Thread(target=upload)
    client.start()
    assert recognising.wait(timeout=10)  # the upload is in its processing slot, being recognised
    assert admission.admitted == 1 and admission.busy == 1
    server.should_exit = True  # what uvicorn's own handler of Ctrl+C and SIGTERM sets
    client.join(timeout=15)
    thread.join(timeout=15)
    assert answered == [200] and not thread.is_alive()
    assert admission.admitted == 0 and admission.busy == 0
    with pytest.raises((httpx.ConnectError, httpx.ConnectTimeout)):  # Windows may time out, not refuse
        httpx.get(f"{base}/v1/health", timeout=2)
