"""Peak process memory of one upload decode, for ``tests/integration/test_upload_memory.py``.

Run as a script in a fresh process: ``python tests/memory_probe.py <image file>``. It decodes the file with
the upload decoder of the default settings and prints one JSON object: the outcome and how far the peak
resident memory of the process rose during the decode. The peak is the operating system's (peak working set
on Windows, maximum resident set size elsewhere), so allocations made by Pillow's C code count; Python's
tracemalloc would not see them. Images come from the calling test and are SYNTHETIC.
"""

from __future__ import annotations

import gc
import json
import sys
import time
from pathlib import Path


def peak_resident_bytes() -> int:
    if str(sys.platform).startswith("win"):  # str(): no narrowing of the platform for the type checker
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

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        windll = ctypes.WinDLL  # type: ignore[attr-defined,unused-ignore]
        kernel32, psapi = windll("kernel32"), windll("psapi")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
        return int(counters.PeakWorkingSetSize)
    import resource  # noqa: PLC0415

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # type: ignore[attr-defined,unused-ignore]
    return int(peak if str(sys.platform) == "darwin" else peak * 1024)


def main() -> None:
    from eye_of_ra.adapters.image_store import ImageInputError  # noqa: PLC0415
    from eye_of_ra.config.settings import Settings  # noqa: PLC0415
    from eye_of_ra.interfaces.composition import make_upload_decoder  # noqa: PLC0415

    decoder = make_upload_decoder(Settings(_env_file=None))
    data = Path(sys.argv[1]).read_bytes()
    gc.collect()
    before = peak_resident_bytes()
    started = time.process_time()
    try:
        decoded, mime = decoder.decode(data)
        outcome = {"mime": mime, "width": decoded.width, "height": decoded.height}
    except ImageInputError as exc:
        outcome = {"refused": exc.kind.value}
    rise = max(0, peak_resident_bytes() - before)
    seconds = round(time.process_time() - started, 2)
    print(json.dumps({**outcome, "peak_rise_mb": round(rise / 2**20, 1), "cpu_seconds": seconds}))  # noqa: T201 - the result goes to the calling test


if __name__ == "__main__":
    main()
