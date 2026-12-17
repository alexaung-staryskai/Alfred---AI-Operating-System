"""v0.8.2: files the AI writes are never left half written (bug FS-3), and exports never replace a file (bug CAL-1).

replace_text / replace_bytes write the new contents to a hidden file in the same folder, flush it to the disk, give
it the old file's permissions, then swap it in with one rename. A crash, a kill or a power cut at any moment leaves
either the old file or the new one, never a mix. (The Markdown editor already saves this way.)

create_new writes a file that must not exist yet: when the name is taken it picks "name (2).ext", "name (3).ext" and
so on, and the file is made with O_EXCL so nothing that appears meanwhile is replaced either.

Licensed under the Apache License, Version 2.0.
"""
import os
import tempfile

TMP_TAG = ".svareon-write"


def _umask():
    """The process umask, read without changing it (os.umask would race with other threads)."""
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("Umask:"):
                    return int(line.split()[1], 8)
    except (OSError, ValueError, IndexError):
        pass
    return 0o022


def _fsync_dir(folder):
    try:
        fd = os.open(folder, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def replace_bytes(path, data):
    """Write `data` to `path` in one step: the old file stays whole until the new one is complete on the disk."""
    folder = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path)[:80] + ".", suffix=TMP_TAG, dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            st = os.stat(path)
            mode = st.st_mode & 0o7777
            try:
                os.chown(tmp, st.st_uid, st.st_gid)
            except OSError:
                pass
        except FileNotFoundError:
            mode = 0o666 & ~_umask()            # a new file gets the usual permissions, not mkstemp's 0600
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        tmp = None
        _fsync_dir(folder)
    finally:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass


def replace_text(path, text):
    """Text version of replace_bytes (UTF-8, line endings exactly as given)."""
    return replace_bytes(path, text.encode("utf-8"))


def free_name(path):
    """`path` if nothing is there, else the first free "name (N).ext" beside it."""
    if not os.path.lexists(path):
        return path
    base, ext = os.path.splitext(path)
    for i in range(2, 1000):
        cand = f"{base} ({i}){ext}"
        if not os.path.lexists(cand):
            return cand
    raise ValueError("There are too many files with that name already.")


def create_new(path, data, mode=0o644):
    """Write bytes to `path`, or to a free "name (N).ext" when `path` is taken; never replaces anything.
    Returns the path written."""
    for _ in range(20):
        cand = free_name(path)
        try:
            fd = os.open(cand, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), mode)
        except FileExistsError:
            continue                            # taken a moment ago: look again
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        return cand
    raise ValueError("Couldn't find a free name for the file.")
