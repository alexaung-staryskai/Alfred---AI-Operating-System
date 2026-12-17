"""v0.8.1: the AI engine (llama-server) stopped, said in plain words, and started again (bug EN-1).

In v0.8.0 the service marked the chat model "ready" once llama-server answered its first health check and never looked
again. When llama-server stopped after that (out of memory, a crash), every task still went to its port and failed in
under a second with the raw "<urlopen error [Errno 111] Connection refused>" on the card, and the ask sorter fell back
to its word rules without saying so ("help me write a proposal" shown as a web search).

Now:
  * a watcher notices when llama-server exits and starts it again (at most RESTART_MAX times in RESTART_WINDOW
    seconds, so a model that can't run on this computer doesn't restart for ever);
  * before a task uses the local model, the service checks the engine is really there (process alive, port open);
  * a refused connection mid-task starts the engine again and the task carries on once, after it loads;
  * if it still can't, the card says "The AI engine isn't running" with what to do, and the raw error goes under
    Details.

Licensed under the Apache License, Version 2.0.
"""
import errno
import socket
import urllib.error

RESTART_MAX = 3
RESTART_WINDOW = 600

DOWN_PLAIN = "The AI engine isn't running, so I couldn't answer this."
DOWN_FIX = ("Press Try again (or reply here): Svareon starts the engine again first. If it keeps stopping, the "
            "computer may be short of memory: close big apps, or pick a smaller model in Settings › Models.")
GAVE_UP_PLAIN = "The AI engine keeps stopping, so Svareon stopped restarting it."
GAVE_UP_FIX = ("Restart the computer, or load the model again in Settings › Models. If it happens again, "
               "pick a smaller model there and send the details to Svareon's makers.")
SLOW_PLAIN = "The AI engine took too long to answer."
SLOW_FIX = "Press Try again. A long ask on a slow computer can take several minutes; a shorter one is quicker."
OTHER_PLAIN = "Something went wrong while working on this."
OTHER_FIX = "Press Try again (or reply here). If it fails again, send the details to Svareon's makers."


class EngineDown(RuntimeError):
    """The local AI engine can't be reached. str() is the plain sentence; .raw is what the connection said."""

    def __init__(self, raw="", gave_up=False):
        super().__init__(GAVE_UP_PLAIN if gave_up else DOWN_PLAIN)
        self.raw = str(raw or "")
        self.gave_up = gave_up


def refused(e):
    """True when an error means nothing is listening on the engine's port (connection refused or reset)."""
    r = getattr(e, "reason", e) if isinstance(e, urllib.error.URLError) and not isinstance(e, urllib.error.HTTPError) else e
    if isinstance(r, (ConnectionRefusedError, ConnectionResetError, BrokenPipeError)):
        return True
    if isinstance(r, OSError) and r.errno in (errno.ECONNREFUSED, errno.ECONNRESET, errno.EPIPE):
        return True
    s = str(r)
    return "Connection refused" in s or "Errno 111" in s or "Connection reset" in s


def port_open(port, host="127.0.0.1", timeout=1.0):
    """False only when the port refuses (nothing listens). A slow answer counts as open: a busy engine is not a
    stopped one."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except (ConnectionRefusedError, ConnectionResetError):
        return False
    except OSError as e:
        return e.errno not in (errno.ECONNREFUSED, errno.ECONNRESET)


def plain_error(e):
    """(plain sentence, what you can do, raw text) for an error that ended a task."""
    if isinstance(e, EngineDown):
        return str(e), (GAVE_UP_FIX if e.gave_up else DOWN_FIX), e.raw
    if refused(e):
        return DOWN_PLAIN, DOWN_FIX, str(e)
    if isinstance(e, (socket.timeout, TimeoutError)) or "timed out" in str(e):
        return SLOW_PLAIN, SLOW_FIX, str(e)
    return OTHER_PLAIN, OTHER_FIX, str(e)


class RestartBudget:
    """At most RESTART_MAX automatic restarts in RESTART_WINDOW seconds."""

    def __init__(self, clock):
        self.clock = clock
        self.times = []

    def take(self):
        t = self.clock()
        self.times = [x for x in self.times if t - x < RESTART_WINDOW]
        if len(self.times) >= RESTART_MAX:
            return False
        self.times.append(t)
        return True

    def reset(self):
        """The person loaded a model themselves (Settings › Models): a fresh budget."""
        self.times = []

    def spent(self):
        t = self.clock()
        return len([x for x in self.times if t - x < RESTART_WINDOW]) >= RESTART_MAX
