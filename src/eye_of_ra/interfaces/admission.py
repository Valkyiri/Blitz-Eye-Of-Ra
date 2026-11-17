"""Admission of uploads (Milestone 11, D-038): how many uploads the service holds, processes and waits for.

Three bounds keep the memory and the worker threads that uploads can take finite:

* **Admission.** At most ``processing + waiting`` uploads are inside the service at once, counted from the
  moment their request arrives, before their body is read. One more is answered at once with 503
  ``overloaded`` and ``Retry-After``; nothing of its body is read or buffered.
* **Processing.** At most ``processing`` uploads are decoded or recognised at a time. An admitted upload waits
  for a processing slot for at most ``wait_seconds`` and is then answered 503 ``overloaded``.
* **Time.** Its body must arrive within ``body_seconds`` (408 ``request_timeout``), and each decoding or
  recognition must end within ``work_seconds`` (503 ``processing_timeout``).

A running thread cannot be stopped. When a request ends before its work does (a deadline passed, the client
went away), the request is answered or cancelled at once, but its processing slot stays taken until the
thread has finished, so the bound on processing always holds. The thread's result or exception is then
collected and dropped: an exception nobody awaited would otherwise be logged by asyncio with its message.

Only the standard library and Starlette are used: one process, one event loop, no external queue.
"""

from __future__ import annotations

import asyncio
import threading
import time
import weakref
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any, Final

from starlette import status
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from eye_of_ra.interfaces.api_errors import (
    OVERLOADED,
    OVERLOADED_DETAIL,
    PROCESSING_TIMEOUT,
    PROCESSING_TIMEOUT_DETAIL,
    REQUEST_TIMEOUT,
    REQUEST_TIMEOUT_DETAIL,
    ApiError,
    error_response,
    routed_path,
)

RETRY_AFTER_SECONDS: Final = 5
"""Sent with every 503 of the admission: about the time two uploads take to process, rounded up."""
UPLOAD_ROUTES: Final = frozenset({"/v1/identify", "/v1/ask"})
"""The routes whose requests carry an image and are admitted, timed and processed under the bounds."""


def overloaded() -> ApiError:
    return ApiError(
        status.HTTP_503_SERVICE_UNAVAILABLE, OVERLOADED, OVERLOADED_DETAIL, retry_after=RETRY_AFTER_SECONDS
    )


class UploadAdmission:
    """The bounds of one service. Counters are shared by every event loop that serves it (the web server runs
    one; a test client may run several); the processing semaphore exists once per event loop."""

    def __init__(
        self,
        *,
        processing: int,
        waiting: int,
        wait_seconds: float,
        work_seconds: float,
        body_seconds: float,
    ) -> None:
        if processing < 1 or waiting < 0 or min(wait_seconds, work_seconds, body_seconds) <= 0:
            raise ValueError("processing must be at least 1, waiting at least 0 and every time positive")
        self.processing = processing
        self.waiting = waiting
        self.capacity = processing + waiting
        self.wait_seconds = wait_seconds
        self.work_seconds = work_seconds
        self.body_seconds = body_seconds
        self._lock = threading.Lock()
        self._admitted = 0
        self._busy = 0
        self._by_loop: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
            weakref.WeakKeyDictionary()
        )

    @property
    def admitted(self) -> int:
        """Uploads inside the service now: processing, waiting, or still sending their body."""
        return self._admitted

    @property
    def busy(self) -> int:
        """Processing slots taken now, including those kept for the threads of requests that already ended."""
        return self._busy

    def try_admit(self) -> bool:
        with self._lock:
            if self._admitted >= self.capacity:
                return False
            self._admitted += 1
            return True

    def leave(self) -> None:
        with self._lock:
            self._admitted -= 1

    def _semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        semaphore = self._by_loop.get(loop)
        if semaphore is None:
            semaphore = asyncio.Semaphore(self.processing)
            self._by_loop[loop] = semaphore
        return semaphore

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[Lease]:
        """One processing slot for the decoding and recognition of one upload, waited for at most
        ``wait_seconds``. Leaving the block releases it, or hands it to the thread still running."""
        semaphore = self._semaphore()
        try:
            async with asyncio.timeout(self.wait_seconds):
                await semaphore.acquire()
        except TimeoutError as exc:
            raise overloaded() from exc
        with self._lock:
            self._busy += 1
        lease = Lease(self, semaphore)
        try:
            yield lease
        finally:
            lease.end()

    def _released(self) -> None:
        with self._lock:
            self._busy -= 1


class Lease:
    """A taken processing slot. Computations run one after another in worker threads, each within
    ``work_seconds``; the slot is released when the request has ended and no computation is still running."""

    def __init__(self, admission: UploadAdmission, semaphore: asyncio.Semaphore) -> None:
        self._admission = admission
        self._semaphore = semaphore
        self._work: asyncio.Future[Any] | None = None
        self._ended = False
        self._released = False

    async def run(self, function: Callable[..., Any], *arguments: Any) -> Any:
        if self._ended or (self._work is not None and not self._work.done()):
            raise RuntimeError("a lease runs one computation at a time, while its request is open")
        work = asyncio.ensure_future(run_in_threadpool(function, *arguments))
        self._work = work
        work.add_done_callback(self._finished)
        # asyncio.wait neither cancels the work nor raises what the work raised; a cancelled request
        # leaves it running, and the slot with it.
        done, _running = await asyncio.wait({work}, timeout=self._admission.work_seconds)
        if not done:
            raise ApiError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                PROCESSING_TIMEOUT,
                PROCESSING_TIMEOUT_DETAIL,
                retry_after=RETRY_AFTER_SECONDS,
            )
        return work.result()

    def _finished(self, work: asyncio.Future[Any]) -> None:
        if not work.cancelled():
            work.exception()  # collected, so asyncio never logs it as "never retrieved", with its message
        if self._ended:
            self._release()

    def end(self) -> None:
        self._ended = True
        if self._work is None or self._work.done():
            self._release()

    def _release(self) -> None:
        if not self._released:
            self._released = True
            self._semaphore.release()
            self._admission._released()


class AdmissionMiddleware:
    """Admits upload requests before their body is read, and gives the body ``body_seconds`` to arrive.
    Other requests pass untouched."""

    def __init__(self, app: ASGIApp, admission: UploadAdmission) -> None:
        self._app = app
        self._admission = admission

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # the path the router matches, without any root path (tourism product T5, final check)
        if scope["type"] != "http" or scope["method"] != "POST" or routed_path(scope) not in UPLOAD_ROUTES:
            await self._app(scope, receive, send)
            return
        if not self._admission.try_admit():
            response = error_response(
                scope,
                status.HTTP_503_SERVICE_UNAVAILABLE,
                OVERLOADED,
                OVERLOADED_DETAIL,
                retry_after=RETRY_AFTER_SECONDS,
            )
            await response(scope, receive, send)
            return
        try:
            await self._app(scope, self._in_time(receive), send)
        finally:
            self._admission.leave()

    def _in_time(self, receive: Receive) -> Receive:
        return receive_within(receive, self._admission.body_seconds)


def receive_within(receive: Receive, seconds: float) -> Receive:
    """``receive`` with a deadline: the whole body must arrive within ``seconds`` of this call (HTTP 408
    ``request_timeout`` beyond); what follows the body is not limited. Uploads use it (Milestone 11), and so
    do the partner portal's requests (tourism product T5, post-fix review N1)."""
    deadline = time.monotonic() + seconds
    complete = False

    async def receive_in_time() -> Message:
        nonlocal complete
        if complete:
            return await receive()
        try:
            async with asyncio.timeout(max(0.0, deadline - time.monotonic())):
                message = await receive()
        except TimeoutError as exc:
            raise ApiError(status.HTTP_408_REQUEST_TIMEOUT, REQUEST_TIMEOUT, REQUEST_TIMEOUT_DETAIL) from exc
        if message["type"] != "http.request" or not message.get("more_body", False):
            complete = True
        return message

    return receive_in_time
