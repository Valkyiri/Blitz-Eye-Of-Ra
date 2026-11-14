"""The HTTP/1.1 protocol ``serve`` runs (Milestone 11, D-038): uvicorn's h11 protocol with a deadline for the
headers of each request.

uvicorn counts every open connection against ``limit_concurrency`` and closes an idle one only after a first
response (``timeout_keep_alive``). A connection that never sends a request, or sends part of one, would stay
open for good, so a local process could hold every connection the server takes and shut everyone else out.
Here a connection must complete the headers of its next request within ``HEADER_SECONDS`` of opening or of
its last response, or it is closed. A request whose headers arrived is not affected: its body has the
deadline of the admission (``admission.py``), its processing that of the processing slot.
"""

from __future__ import annotations

import asyncio
from typing import Any, Final

from uvicorn.protocols.http.h11_impl import H11Protocol

HEADER_SECONDS: Final = 10.0


class HeaderDeadlineH11Protocol(H11Protocol):
    header_seconds: float = HEADER_SECONDS

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._header_deadline: asyncio.TimerHandle | None = None

    def connection_made(self, transport: asyncio.Transport) -> None:  # type: ignore[override]
        super().connection_made(transport)
        self._start_header_deadline()

    def connection_lost(self, exc: Exception | None) -> None:
        self._cancel_header_deadline()
        super().connection_lost(exc)

    def on_response_complete(self) -> None:
        super().on_response_complete()
        if not self.transport.is_closing():
            self._start_header_deadline()  # the next request on this connection has the same deadline

    def _start_header_deadline(self) -> None:
        self._cancel_header_deadline()
        self._header_deadline = self.loop.call_later(self.header_seconds, self._headers_overdue)

    def _cancel_header_deadline(self) -> None:
        if self._header_deadline is not None:
            self._header_deadline.cancel()
            self._header_deadline = None

    def _headers_overdue(self) -> None:
        self._header_deadline = None
        if self.cycle is not None and not self.cycle.response_complete:
            return  # a request is being handled: its headers arrived in time
        if not self.transport.is_closing():
            self.transport.close()
