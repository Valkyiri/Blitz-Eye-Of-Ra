"""Operational counters of the service (Milestone 11, D-038): in memory, bounded and privacy-safe.

Every key is a value of the service, never of a client: the route as declared (``-`` for a path the
application does not declare), the HTTP status (``0`` when no response was sent), the error code of the
contract, the processing stage (``decode``, ``recognise``) and its outcome (``succeeded``,
``refused:<kind of the image problem>``, ``failed``, ``cancelled``, ``processing_timeout``). So the number of
keys is fixed by the code, whatever clients send, and no file name, question, image, header, cookie, address
or identifier of a client can appear. Durations are summarised as count, sum, maximum and eleven buckets (ten
bounds and one above the last), so memory does not grow with the number of requests.

Responses the web server sends itself never come from the application: its 503 beyond the connection limit is
not counted at all, and a request still running when the graceful shutdown ends is counted with status ``0``
and outcome ``cancelled``, although the web server answers it 500.

Read through ``GET /v1/metrics``, answered only to a loopback client.
"""

from __future__ import annotations

import threading
import time
from collections import Counter
from typing import Any, Final

STAGES: Final = ("decode", "recognise")
BUCKET_BOUNDS: Final = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0)
"""Upper bounds (seconds) of the duration buckets; a last bucket counts everything above."""
UNMATCHED_ROUTE: Final = "-"


class DurationSummary:
    """Count, sum, maximum and fixed buckets of the durations of one stage's successful computations."""

    def __init__(self) -> None:
        self.count = 0
        self.total = 0.0
        self.maximum = 0.0
        self.buckets = [0] * (len(BUCKET_BOUNDS) + 1)

    def add(self, seconds: float) -> None:
        self.count += 1
        self.total += seconds
        self.maximum = max(self.maximum, seconds)
        index = next((i for i, bound in enumerate(BUCKET_BOUNDS) if seconds <= bound), len(BUCKET_BOUNDS))
        self.buckets[index] += 1

    def as_dict(self) -> dict[str, Any]:
        labels = [f"le_{bound:g}" for bound in BUCKET_BOUNDS] + ["above"]
        return {
            "count": self.count,
            "sum_seconds": round(self.total, 6),
            "max_seconds": round(self.maximum, 6),
            "buckets": dict(zip(labels, self.buckets, strict=True)),
        }


class ServiceMetrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started = time.monotonic()
        self._requests: Counter[tuple[str, int]] = Counter()
        self._errors: Counter[str] = Counter()
        self._outcomes: dict[str, Counter[str]] = {stage: Counter() for stage in STAGES}
        self._durations = {stage: DurationSummary() for stage in STAGES}

    def record_request(self, route: str, status: int, code: str | None) -> None:
        """One finished request: its route as declared by the application (``-`` for a path it does not
        declare; ``api_errors.declared_route``, never the path a client sent), status and error code."""
        with self._lock:
            self._requests[(route or UNMATCHED_ROUTE, status)] += 1
            if code is not None:
                self._errors[code] += 1

    def record_stage(self, stage: str, outcome: str, seconds: float) -> None:
        """One computation of ``stage`` and how it ended; the duration counts when it succeeded."""
        if stage not in self._outcomes:
            raise ValueError(f"unknown stage {stage!r}")
        with self._lock:
            self._outcomes[stage][outcome] += 1
            if outcome == "succeeded":
                self._durations[stage].add(seconds)

    def snapshot(self, load: dict[str, int]) -> dict[str, Any]:
        with self._lock:
            requests: dict[str, dict[str, int]] = {}
            for (route, status), count in sorted(self._requests.items()):
                requests.setdefault(route, {})[str(status)] = count
            return {
                "uptime_seconds": round(time.monotonic() - self._started, 3),
                "requests": requests,
                "errors": dict(sorted(self._errors.items())),
                "processing": {
                    stage: dict(sorted(counter.items())) for stage, counter in self._outcomes.items()
                },
                "durations": {stage: summary.as_dict() for stage, summary in self._durations.items()},
                "load": dict(load),
            }
