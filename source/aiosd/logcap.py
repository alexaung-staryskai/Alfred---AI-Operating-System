"""v0.8.2: Svareon's own logs stay small (bug LOG-1).

The AI engine's log (llama-server.log) grew without limit, and so could the service's and the desk's. Without
logrotate, the service caps them itself:
  * rotate(path) before a log is opened for a new engine: over MAX_BYTES it becomes path.1 (an older path.1 goes),
    so at most two files of about MAX_BYTES each are kept;
  * trim(path) while a program is still writing it (the service's watcher calls it about once a minute): the end of
    the log is copied to path.1 and the log is cut to nothing. Every writer opens these logs for appending
    (">>" in aios-session, "ab" in the service), so it carries on at the new end and nothing it writes later is lost.
The system journal has its own cap in /etc/systemd/journald.conf.d/50-svareon.conf.

Licensed under the Apache License, Version 2.0.
"""
import os

MAX_BYTES = 5 * 1024 * 1024


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return -1


def rotate(path, max_bytes=MAX_BYTES):
    """Before opening: a log over max_bytes becomes path.1. True when it rotated."""
    if _size(path) <= max_bytes or os.path.islink(path):
        return False
    try:
        os.replace(path, path + ".1")
        return True
    except OSError:
        return False


def trim(path, max_bytes=MAX_BYTES):
    """While a program appends to it: keep the last max_bytes in path.1 and empty the log. True when it trimmed."""
    size = _size(path)
    if size <= max_bytes or os.path.islink(path):
        return False
    try:
        with open(path, "rb") as f:
            f.seek(max(0, size - max_bytes))
            tail = f.read(max_bytes)
        nl = tail.find(b"\n")
        if 0 <= nl < 4096:
            tail = tail[nl + 1:]                # start at a whole line
        tmp = path + ".1.tmp"
        with open(tmp, "wb") as f:
            f.write(tail)
        os.replace(tmp, path + ".1")
        os.truncate(path, 0)
        return True
    except OSError:
        return False


def trim_all(paths, max_bytes=MAX_BYTES):
    """trim() each log; returns the ones that were trimmed."""
    return [p for p in paths if trim(p, max_bytes)]
