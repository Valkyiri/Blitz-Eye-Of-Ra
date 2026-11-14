"""Load test of a running ``eye-of-ra serve`` (Milestone 11: AC-15 latency, NFR-3 concurrency, memory).

Run as a script against a service already listening:
``python tests/service_load.py <base URL> <server pid> <requests per level> [<concurrency> ...]``.
It uploads CALIBRATION-split photographs only (taken from the slice manifest and checked to be ``calib``
before any file is opened; never ``test``, never ``holdout``), as stored, to ``/v1/identify`` and to
``/v1/ask``, at each concurrency level, and prints one JSON object: per route and level the p50, p95 and
maximum latency and the statuses; the service's working set (Windows) or resident set (elsewhere) before and
after, and its peak; and the machine it ran on. The numbers describe this machine only.
"""

from __future__ import annotations

import asyncio
import json
import os
import platform
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data" / "manifests" / "slice-0.2.0" / "manifest.jsonl"
STORE = ROOT / "data" / "store"
QUESTIONS = ("When was it built?", "Who built it?", "Where is it?")
PHOTOGRAPHS = 20


def calibration_photographs(count: int) -> list[bytes]:
    """The first ``count`` calibration images of the manifest by id; nothing else is read."""
    ids: list[str] = []
    with MANIFEST.open(encoding="utf-8") as handle:
        for line in handle:
            record = json.loads(line)
            if record.get("split") == "calib" and record.get("image_id"):
                ids.append(str(record["image_id"]))
    chosen = sorted(ids)[:count]
    if len(chosen) != count:
        raise SystemExit("not enough calibration images")
    return [(STORE / image_id[4:6] / f"{image_id}.jpg").read_bytes() for image_id in chosen]


def process_memory(pid: int) -> dict[str, float]:
    """Current and peak memory of another process in MB: working set on Windows, resident set elsewhere."""
    if str(sys.platform).startswith("win"):
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        windll = ctypes.WinDLL  # type: ignore[attr-defined,unused-ignore]
        kernel32, psapi = windll("kernel32"), windll("psapi")
        kernel32.OpenProcess.restype = wintypes.HANDLE
        handle = kernel32.OpenProcess(0x1000 | 0x0010, False, pid)  # query limited information, VM read
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
        kernel32.CloseHandle(handle)
        return {
            "current_mb": round(counters.WorkingSetSize / 2**20, 1),
            "peak_mb": round(counters.PeakWorkingSetSize / 2**20, 1),
        }
    values: dict[str, float] = {}
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        name, _sep, rest = line.partition(":")
        if name in {"VmRSS", "VmHWM"}:
            values["current_mb" if name == "VmRSS" else "peak_mb"] = round(int(rest.split()[0]) / 1024, 1)
    return values


async def level(
    client: httpx.AsyncClient, route: str, photographs: list[bytes], total: int, clients: int
) -> dict[str, Any]:
    latencies: list[float] = []
    statuses: Counter[int] = Counter()
    queue = list(range(total))

    async def worker() -> None:
        while queue:
            index = queue.pop()
            files = {"image": ("photo.jpg", photographs[index % len(photographs)], "image/jpeg")}
            data = {"question": QUESTIONS[index % len(QUESTIONS)]} if route == "/v1/ask" else None
            started = time.perf_counter()
            response = await client.post(route, files=files, data=data)
            latencies.append(time.perf_counter() - started)
            statuses[response.status_code] += 1

    await asyncio.gather(*(worker() for _ in range(clients)))
    latencies.sort()

    def at(share: float) -> float:
        return round(latencies[min(len(latencies) - 1, int(share * len(latencies)))], 3)

    return {"p50_s": at(0.5), "p95_s": at(0.95), "max_s": round(latencies[-1], 3), "statuses": dict(statuses)}


async def run(base: str, total: int, levels: list[int]) -> dict[str, Any]:
    photographs = calibration_photographs(PHOTOGRAPHS)
    results: dict[str, Any] = {}
    async with httpx.AsyncClient(base_url=base, timeout=300) as client:
        for route in ("/v1/identify", "/v1/ask"):  # warm-up: one request each, not measured
            await level(client, route, photographs, 1, 1)
        for clients in levels:
            for route in ("/v1/identify", "/v1/ask"):
                results[f"{route} x{clients}"] = await level(client, route, photographs, total, clients)
    return results


def main() -> None:
    base, pid, total = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    levels = [int(value) for value in sys.argv[4:]] or [1, 5]
    before = process_memory(pid)
    started = time.perf_counter()
    results = asyncio.run(run(base, total, levels))
    elapsed = time.perf_counter() - started
    print(  # noqa: T201 - the result is the output of the script
        json.dumps(
            {
                "machine": {
                    "platform": platform.platform(),
                    "processor": platform.processor(),
                    "logical_cpus": os.cpu_count(),
                    "python": platform.python_version(),
                },
                "photographs": f"{PHOTOGRAPHS} calibration images (split calib, slice-0.2.0)",
                "requests_per_level": total,
                "results": results,
                "server_memory_before": before,
                "server_memory_after": process_memory(pid),
                "elapsed_s": round(elapsed, 1),
            }
        )
    )


if __name__ == "__main__":
    main()
