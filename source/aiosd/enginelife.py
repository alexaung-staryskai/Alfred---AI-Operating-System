"""v0.8.2: the AI engine lives and dies with the Svareon service (bug EN-2).

When the service (aiosd) stopped without a clean shutdown, llama-server was left running, and the next service
started a second one: the model sat in memory twice. Now:
  * popen() starts an engine (the chat model's or the embedding model's llama-server) through `setpriv --pdeathsig
    KILL`, so the kernel stops it the moment the service is gone, however the service ended. The parent-death signal
    belongs to the thread that started the process, so every engine is started from one thread that lives as long
    as the service (a request's thread ends when the request does, and would take the engine with it);
  * popen() writes the engine's process id to engine-<port>.pid beside its log;
  * prepare() runs before each start: an engine of ours that is still there for the same port (from the pid file,
    or found among this user's processes by its command line) is stopped, and the log is capped (logcap.py).
Only processes of this user whose command line is the engine's program with "--port <port>" are ever stopped.

Licensed under the Apache License, Version 2.0.
"""
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time

import logcap

_setpriv = None


def setpriv():
    """The setpriv command when it can set a parent-death signal (util-linux 2.33 and later), else ""."""
    global _setpriv
    if _setpriv is None:
        _setpriv = ""
        exe = os.environ.get("AIOS_SETPRIV") or shutil.which("setpriv") or ""
        if exe and os.environ.get("AIOS_SETPRIV") != "off":
            try:
                r = subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=5)
                if "--pdeathsig" in r.stdout + r.stderr:
                    _setpriv = exe
            except (OSError, subprocess.SubprocessError):
                pass
    return _setpriv


# ---------------------------------------------------------------- one long-lived thread starts every engine
class _Spawner:
    def __init__(self):
        self.q = queue.Queue()
        self.lock = threading.Lock()
        self.thread = None

    def _loop(self):
        while True:
            argv, kw, box, done = self.q.get()
            try:
                box["proc"] = subprocess.Popen(argv, **kw)
            except BaseException as e:  # noqa: BLE001 - handed back to the caller
                box["error"] = e
            done.set()

    def run(self, argv, kw):
        with self.lock:
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._loop, name="aios-engine-spawner", daemon=True)
                self.thread.start()
        box, done = {}, threading.Event()
        self.q.put((argv, kw, box, done))
        done.wait()
        if "error" in box:
            raise box["error"]
        return box["proc"]


_SPAWNER = _Spawner()


def pid_file(log_path, port):
    return os.path.join(os.path.dirname(os.path.abspath(log_path)), f"engine-{int(port)}.pid")


def popen(argv, port, log_path, **kw):
    """subprocess.Popen(argv, **kw) for an engine, tied to this service, with its pid file written."""
    sp = setpriv()
    full = [sp, "--pdeathsig", "KILL", "--"] + list(argv) if sp else list(argv)
    proc = _SPAWNER.run(full, kw)
    try:
        with open(pid_file(log_path, port), "w") as f:
            f.write(f"{proc.pid}\n")
    except OSError:
        pass
    return proc


# ---------------------------------------------------------------- a stale engine on our port
def _cmdline(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return [x.decode("utf-8", "replace") for x in f.read().split(b"\0") if x]
    except OSError:
        return []


def _ours(pid):
    try:
        return os.stat(f"/proc/{pid}").st_uid == os.getuid()
    except OSError:
        return False


def is_engine(argv, port, bin_path):
    """True when a command line is the engine program serving `port`."""
    if not argv:
        return False
    names = {os.path.basename(bin_path or ""), "llama-server"} - {""}
    prog = any(os.path.basename(a) in names for a in argv[:2])
    try:
        i = argv.index("--port")
        on_port = argv[i + 1] == str(int(port))
    except (ValueError, IndexError):
        on_port = False
    return prog and on_port


def find_stale(port, bin_path, log_path=None):
    """Process ids of this user's engines for `port` (from the pid file and the process list)."""
    me, found = os.getpid(), set()
    cands = []
    if log_path:
        try:
            with open(pid_file(log_path, port)) as f:
                cands.append(int(f.read().split()[0]))
        except (OSError, ValueError, IndexError):
            pass
    try:
        cands += [int(n) for n in os.listdir("/proc") if n.isdigit()]
    except OSError:
        pass
    for pid in cands:
        if pid != me and pid not in found and _ours(pid) and is_engine(_cmdline(pid), port, bin_path):
            found.add(pid)
    return sorted(found)


def _gone(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split(")")[-1].split()[0] == "Z"
    except OSError:
        return True


def stop_stale(port, bin_path, log_path=None, wait=5.0):
    """Stop every engine of ours still serving `port` (polite first, then for sure). Returns the pids stopped."""
    pids = find_stale(port, bin_path, log_path)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid in pids:
            try:
                if os.getpgid(pid) == pid:
                    os.killpg(pid, sig)          # started in its own session: its helpers go too
                else:
                    os.kill(pid, sig)
            except OSError:
                pass
        t_end = time.time() + (wait if sig == signal.SIGTERM else 2.0)
        while time.time() < t_end and not all(_gone(p) for p in pids):
            time.sleep(0.1)
        if all(_gone(p) for p in pids):
            break
    return pids


def prepare(log_path, port, bin_path):
    """Before an engine starts: an old engine of ours on the same port is stopped and the log is capped."""
    stale = stop_stale(port, bin_path, log_path)
    if stale:
        print(f"aiosd: stopped an engine left from before on port {port} (pid {', '.join(map(str, stale))})",
              file=sys.stderr, flush=True)
    logcap.rotate(log_path)
    return stale
