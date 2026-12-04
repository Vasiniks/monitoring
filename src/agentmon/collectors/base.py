from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator

try:
    import orjson

    def loads(b: bytes | str):
        return orjson.loads(b)
except ImportError:  # pragma: no cover
    import json

    def loads(b: bytes | str):
        return json.loads(b)


from ..store import Store

Progress = Callable[[str], None]


class Collector:
    """One harness. ``scan`` must be incremental and idempotent."""

    harness: str = ""
    label: str = ""

    def available(self) -> bool:
        raise NotImplementedError

    def scan(self, store: Store, progress: Progress) -> set[str]:
        """Index new data; return the set of session uids touched."""
        raise NotImplementedError

    def live(self) -> dict[str, dict]:
        """uid -> info for sessions that are running right now (best effort)."""
        return {}


def parse_ts(value) -> float | None:
    """ISO-8601 string / epoch s / ms / us -> epoch seconds."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        if v > 1e17:
            return v / 1e9
        if v > 1e14:
            return v / 1e6
        if v > 1e11:
            return v / 1e3
        return v
    try:
        s = str(value)
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def read_new_lines(path: Path, offset: int) -> tuple[Iterator[bytes], Callable[[], int]]:
    """Yield complete lines appended after ``offset``.

    Returns (iterator, end_offset_fn); call end_offset_fn() after exhausting the
    iterator to get the offset just past the last complete line consumed.
    """
    pos = [offset]

    def gen() -> Iterator[bytes]:
        with open(path, "rb") as fh:
            fh.seek(offset)
            for line in fh:
                if not line.endswith(b"\n"):
                    break  # partial line still being written
                pos[0] += len(line)
                yield line

    return gen(), lambda: pos[0]


def file_sig(path: Path) -> tuple[int, float] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_size, st.st_mtime


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return False
            code = ctypes.c_ulong()
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            kernel32.CloseHandle(handle)
            return bool(ok) and code.value == 259  # STILL_ACTIVE
        except Exception:
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def clip(text: str | None, n: int = 400) -> str | None:
    if not text:
        return None
    text = " ".join(str(text).split())
    return text[:n]
