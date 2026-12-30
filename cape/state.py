"""Where cape keeps its machine state (~/.cape/, or $CAPE_HOME), written as JSON, atomically; and the one lock that
the Job Pool and the rover registry share."""
from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import tempfile
from pathlib import Path


def home() -> Path:
    """$CAPE_HOME if set (tests always set it), else ~/.cape."""
    return Path(os.environ.get("CAPE_HOME") or Path.home() / ".cape")


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def write_json(path: Path, data) -> None:
    """Write to a temporary file next to `path`, then rename: readers never see half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def read_json(path: Path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


@contextlib.contextmanager
def lock(blocking: bool = True):
    """~/.cape/pool.lock, shared by the Job Pool (lab_infra) and the rover registry (members), so that what one checks
    the other cannot change in between (e.g. abort against submit). Yields False when not blocking and another
    process holds it. Not reentrant: code that holds it calls only functions that do not take it again."""
    f = home() / "pool.lock"
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "w") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
