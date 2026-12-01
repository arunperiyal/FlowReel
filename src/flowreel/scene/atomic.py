"""A JSON record in a folder that several processes add to at once.

A render split into Slurm tasks (or ``-j`` processes) draws different frames of one shot
into one folder, and each adds its frames to ``.keys.json`` and ``.views.json``. Writing
the file whole from each process's own copy loses the other processes' entries, and a
temporary file with a shared name makes the loser of ``os.replace`` fail. Here a
process takes a lock, reads what is in the file *now*, adds its entries, and writes
through a temporary file of its own.
"""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path

try:                                    # POSIX; on Windows the lock is skipped
    import fcntl
except ImportError:                     # pragma: no cover
    fcntl = None


@contextmanager
def _locked(path: Path):
    """Hold an exclusive lock on ``<path>.lock`` while the block runs."""
    if fcntl is None:                   # pragma: no cover
        yield
        return
    with open(path.with_name(path.name + ".lock"), "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def read_json(path: str | Path) -> dict:
    """The dict in the JSON file ``path``; empty when it is missing or unreadable."""
    try:
        data = json.loads(Path(path).read_text())
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def merge_json(path: str | Path, entries: dict) -> dict:
    """Add ``entries`` to the dict stored in the JSON file ``path`` and save it.

    Entries already in the file, from other processes, are kept; for a name in both,
    ``entries`` wins. Locked, and written through a temporary file named for the
    process, so concurrent callers neither lose each other's entries nor fail.
    Returns the merged dict.
    """
    path = Path(path)
    with _locked(path):
        record = read_json(path)
        record.update(entries)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.part")
        tmp.write_text(json.dumps(record, indent=0, sort_keys=True))
        os.replace(tmp, path)
    return record
