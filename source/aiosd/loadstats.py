"""Per-task CPU, memory and GPU use, sampled once a second from /proc (and nvidia-smi).

How the numbers are made, so the desk can say it plainly:
  * CPU: the processes a task started (its commands, installs) are counted for that
    task. The model runtime (llama-server) is one shared process; its CPU time is
    given to the task that is using the model at that moment.
  * Memory: the task's own processes, plus its share of the loaded model (the model's
    memory divided by the tasks that are using it).
  * GPU: only with an NVIDIA card and nvidia-smi. The card's busy share goes to the
    task using the model; with no such card the GPU figure is left empty.
All figures are a percent of the whole computer (all cores, all RAM, the whole card).

Licensed under the Apache License, Version 2.0.
"""
import collections
import os
import shutil
import subprocess
import threading
import time

TICK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
NCPU = os.cpu_count() or 1
HISTORY = 60


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


def proc_stat(pid):
    """(ppid, pgrp, cpu ticks incl. waited-for children) for one process, or None."""
    s = _read(f"/proc/{pid}/stat")
    if not s:
        return None
    rest = s[s.rfind(")") + 2:].split()
    try:
        # fields after the name: state ppid pgrp session ... utime(12) stime(13) cutime(14) cstime(15)
        return int(rest[1]), int(rest[2]), sum(int(x) for x in rest[11:15])
    except (IndexError, ValueError):
        return None


def proc_rss(pid):
    s = _read(f"/proc/{pid}/statm").split()
    return int(s[1]) * PAGE if len(s) > 1 else 0


def machine():
    """Whole-computer CPU ticks (busy, total) and memory (used, total) in bytes."""
    cpu = _read("/proc/stat").split("\n", 1)[0].split()[1:]
    vals = [int(x) for x in cpu[:8]] if cpu else [0]
    idle = (vals[3] + vals[4]) if len(vals) > 4 else 0
    mem = {}
    for line in _read("/proc/meminfo").splitlines():
        k, _, v = line.partition(":")
        mem[k] = int(v.split()[0]) * 1024 if v.split() else 0
    total = mem.get("MemTotal", 0)
    return sum(vals) - idle, sum(vals), total - mem.get("MemAvailable", 0), total


def gpu_now():
    """(busy percent, memory used MiB, memory total MiB) of the first NVIDIA card, or None."""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3)
        u, used, tot = [float(x) for x in r.stdout.strip().splitlines()[0].split(",")]
        return u, used, tot
    except Exception:  # noqa: BLE001
        return None


class Sampler:
    def __init__(self, svc):
        self.svc = svc
        self.prev = {}            # pid -> cpu ticks at the last sample
        self.prev_machine = None
        self.summary = {"cpu": 0.0, "mem": 0.0, "gpu": None, "mem_used": 0, "mem_total": 0}
        self.has_gpu = shutil.which("nvidia-smi") is not None
        self._gpu_seen = 0

    def start(self):
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        last = time.time()
        while True:
            time.sleep(1.0)
            t = time.time()
            try:
                self.sample(t - last)
            except Exception:  # noqa: BLE001
                pass
            last = t

    def sample(self, dt):
        svc = self.svc
        busy, total, used, mtotal = machine()
        if self.prev_machine:
            db, dtot = busy - self.prev_machine[0], total - self.prev_machine[1]
            self.summary["cpu"] = round(100.0 * db / dtot, 1) if dtot > 0 else 0.0
        self.prev_machine = (busy, total)
        self.summary["mem"] = round(100.0 * used / mtotal, 1) if mtotal else 0.0
        self.summary["mem_used"], self.summary["mem_total"] = used, mtotal
        g = gpu_now() if self.has_gpu else None
        self.summary["gpu"] = round(g[0], 1) if g else None

        with svc.lock:
            tasks = [svc.tasks[i] for i in svc.order[:60]]
        live = [t for t in tasks if t.status in ("queued", "thinking", "running", "needs_you")]
        # Roots: the first process of each command a task started, and the model runtime.
        roots = {}
        for t in live:
            for pid in t.pgids:
                roots[pid] = t.id
        model_pid = getattr(getattr(svc.runtime, "proc", None), "pid", None)
        if model_pid:
            roots[model_pid] = "__model__"
        # One pass over /proc. A process belongs to a root if the root is it, its group
        # or one of its parents (sandboxed commands start their own session).
        procs = {}
        for name in os.listdir("/proc"):
            if name.isdigit():
                st = proc_stat(int(name))
                if st:
                    procs[int(name)] = st
        cpu_ticks, rss = collections.Counter(), collections.Counter()
        model_ticks, model_rss = 0, 0
        seen = {}
        for pid, (ppid, pgrp, ticks) in procs.items():
            owner, cur, hops = roots.get(pid) or roots.get(pgrp), ppid, 0
            while owner is None and cur > 1 and hops < 12:
                owner = roots.get(cur)
                cur = procs.get(cur, (0,))[0]
                hops += 1
            if not owner:
                continue
            delta = ticks - self.prev.get(pid, ticks)
            seen[pid] = ticks
            if owner == "__model__":
                model_ticks += max(0, delta)
                model_rss += proc_rss(pid)
            else:
                cpu_ticks[owner] += max(0, delta)
                rss[owner] += proc_rss(pid)
        self.prev = seen
        scale = 100.0 / (TICK * max(dt, 0.2) * NCPU)
        # The model's time goes to the task holding the model slot; its memory is shared
        # by every task that has used the model and is not finished.
        holder = svc.model_holder
        users = [t for t in live if t.used_model] or ([holder] if holder else [])
        for t in live:
            c = cpu_ticks[t.id] * scale
            m = rss[t.id]
            gp = None
            if holder is t:
                c += model_ticks * scale
                if g and getattr(svc.runtime, "gpu", False):
                    gp = g[0]
            if t in users and users:
                m += model_rss / len(users)
            if g and gp is None:
                gp = 0.0
            if t.paused:
                c, gp = 0.0, (0.0 if gp is not None else None)
            t.load_sample(min(100.0, round(c, 1)), round(100.0 * m / mtotal, 1) if mtotal else 0.0,
                          None if gp is None else round(gp, 1), m)
        self.summary["model_mem"] = model_rss
