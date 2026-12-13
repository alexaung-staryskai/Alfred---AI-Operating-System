"""How far the chat model has loaded, for the progress card ("Loading Qwen3.5 4B · 42% · about 18 s left").

llama-server maps the model file into memory and reads it as it goes, so the part of the file that is in memory
(the process's resident memory, file-backed pages included: VmRSS in /proc/<pid>/status) grows towards the file's
size. That gives the first and longest step. Its own log lines then say when it sets up memory for the context and
when it warms up. The time left comes from how fast the percentage has been going up.

Licensed under the Apache License, Version 2.0.
"""
import os
import re
import time

STEPS = ("Reading the model file", "Setting up memory", "Warming up")
# Where each step starts and ends on the 0-100 bar.
SPAN = ((0, 85), (85, 95), (95, 99))
LOG_MEMORY = re.compile(r"llama_context|llama_kv_cache|kv_self|KV buffer|n_ctx\s*=|llama_init_from_model", re.I)
LOG_WARM = re.compile(r"warming up|warmup", re.I)


def rss_bytes(pid):
    """Resident memory of a process: anonymous plus file-backed pages (the mapped model file counts)."""
    vals = {}
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                k, _, v = line.partition(":")
                if k in ("VmRSS", "RssAnon", "RssFile"):
                    vals[k] = int(v.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    if "RssAnon" in vals or "RssFile" in vals:
        return vals.get("RssAnon", 0) + vals.get("RssFile", 0)
    return vals.get("VmRSS")


def log_since(path, offset):
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            return f.read(200_000).decode("utf-8", "replace")
    except OSError:
        return ""


class Tracker:
    """One model load. sample() is cheap and is called each time the desk asks for the state."""

    def __init__(self, pid, path, log_path):
        self.pid, self.path, self.log_path = pid, path, log_path
        self.t0 = time.time()
        try:
            self.size = os.path.getsize(path)
        except OSError:
            self.size = 0
        try:
            self.log_off = os.path.getsize(log_path)
        except OSError:
            self.log_off = 0
        self.base = None            # resident memory before the model counts (the program itself)
        self.step = 0
        self.pct = 0
        self.history = []           # (time, pct)

    def sample(self):
        now = time.time()
        rss = rss_bytes(self.pid)
        if rss is not None and self.base is None:
            self.base = rss
        text = log_since(self.log_path, self.log_off)
        if LOG_WARM.search(text):
            self.step = max(self.step, 2)
        elif LOG_MEMORY.search(text):
            self.step = max(self.step, 1)
        read = 0.0
        if rss is not None and self.size:
            read = max(0.0, min(1.0, (rss - (self.base or 0)) / self.size))
            if read >= 0.98:
                self.step = max(self.step, 1)
        lo, hi = SPAN[self.step]
        if self.step == 0:
            pct = lo + (hi - lo) * read
        else:
            # A later step has no measure of its own: creep forward within it, so the bar never stands still.
            since = now - (self.history[-1][0] if self.history else self.t0)
            pct = max(self.pct, lo) + min(1.0, since / 6.0) * (hi - max(self.pct, lo)) * 0.25
        self.pct = int(max(self.pct, min(99, pct)))
        self.history = (self.history + [(now, self.pct)])[-30:]
        return self.public(read)

    def eta(self):
        h = [x for x in self.history if x[0] >= time.time() - 20]
        if len(h) < 2 or h[-1][1] <= h[0][1]:
            return None
        rate = (h[-1][1] - h[0][1]) / max(0.1, h[-1][0] - h[0][0])     # percent per second
        return max(1, int(round((100 - self.pct) / rate)))

    def public(self, read=0.0):
        steps = []
        for i, label in enumerate(STEPS):
            steps.append({"label": label, "state": "done" if i < self.step else "now" if i == self.step else "next"})
        return {"pct": self.pct, "eta_s": self.eta(), "steps": steps, "read_bytes": int(read * self.size), "size": self.size,
                "seconds": int(time.time() - self.t0)}
