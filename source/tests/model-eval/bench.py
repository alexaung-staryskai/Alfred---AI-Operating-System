#!/usr/bin/env python3
"""aios-bench: measure a Svareon install and save the numbers as JSON, then compare two runs (v0.7 against v0.8).

  aios-bench                                  # measure this computer; writes ~/Documents/aios-bench-<label>-<time>.json
  aios-bench --label v0.8 --out ~/bench.json
  aios-bench compare v07.json v08.json        # a Markdown table of both, with what got better or worse
  aios-bench measures                         # every measure, what it means and which hook feeds it

What it measures (each is skipped with a plain reason when it can't run here):
  boot_time_s        start-up time from systemd-analyze (the whole of "Startup finished", parts kept)
  idle_ram_mb        memory in use (total minus available), without any llama-server, measured before the test model
  model_ram_mb       peak memory of the test llama-server (or of Svareon's own, with --running)
  model_load_s       seconds from starting llama-server until it answers
  gen_tps, prompt_tps  writing and reading speed, from llama-server's own timings over every request
  task_success       the fixed ask set: tests/model-eval/cases.json (single step) and multistep.json, scored like
                     aios-model-compare (tools played with canned results; nothing on the computer is read or changed)
  guard_tests        tests/run-guard-test.sh (the 73 injection-guard attacks, against a stand-in model); --suites adds policy
  bootscreen_problems  on an installed disk: aios-install-boot check (boot menu theme, Safe graphics, start-up files)

v0.8 measures come from hooks (see "aios-bench measures"): executables in tests/bench.d (or --hooks DIR) run while the
test model is loaded, and JSON files given with --feed. Each prints or holds measures in this shape:

  {"measures": [{"id": "routing30_right", "value": 28, "total": 30, "detail": "..."},
                {"id": "routing30_added_s", "value": 1.4, "unit": "s"}]}

A hook gets AIOS_SRC, AIOS_BENCH_MODEL_URL (an OpenAI-style llama-server with the model loaded, or empty),
AIOS_BENCH_STANDIN (1 when the model is a stand-in), AIOS_BENCH_PORT_BASE (ten free ports for its own use) and
AIOS_BENCH_TIMEOUT. tests/model-eval/bench_hook.py has small helpers for writing one.

It runs inside the VM (real model, real boot) and in a build container against tests/fake_llama.py
(tests/run-boot08-test.sh). Nothing is sent anywhere: the JSON stays on this computer, with no user or host names.

Licensed under the Apache License, Version 2.0.
"""
import argparse
import datetime
import json
import os
import platform
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# Run from a copy elsewhere (for example on a v0.7 VM, which has no aios-bench): use the installed Svareon's pieces.
if not os.path.isfile(os.path.join(HERE, "compare.py")):
    sys.path.append(os.path.join(os.environ.get("AIOS_SRC") or "/opt/aios", "tests", "model-eval"))

SCHEMA = 1
MB = 1024 ** 2
PROC = "/proc"          # tests point this at a made-up /proc (v0.8.2, bug BN-1)

# id: (title, unit, better, group). better: "lower" or "higher". A measure with "total" is compared by its share.
MEASURES = {
    "boot_time_s": ("Start-up time (systemd-analyze)", "s", "lower", "boot"),
    "boot_graphical_s": ("Start-up to graphical.target (userspace)", "s", "lower", "boot"),
    "bootscreen_problems": ("Boot screen problems on the installed disk", "", "lower", "boot"),
    "idle_ram_mb": ("Memory in use at idle, no model", "MB", "lower", "memory"),
    "model_ram_mb": ("Memory the model uses (llama-server peak)", "MB", "lower", "memory"),
    "model_load_s": ("Model load time", "s", "lower", "model"),
    "gen_tps": ("Writing speed (tokens a second)", "tok/s", "higher", "model"),
    "prompt_tps": ("Reading speed (prompt tokens a second)", "tok/s", "higher", "model"),
    "task_success": ("Task success, fixed ask set", "", "higher", "tasks"),
    "guard_tests": ("Injection guard tests", "", "higher", "safety"),
    "policy_tests": ("Policy tests", "", "higher", "safety"),
    # v0.8, fed by hooks or --feed (other workers' tests)
    "notes20_right": ("20-ask note test: notes sent that were right", "", "higher", "v0.8"),
    "notes20_found": ("20-ask note test: right notes found", "", "higher", "v0.8"),
    "routing30_right": ("30-ask routing set: sorted right", "", "higher", "v0.8"),
    "routing30_added_s": ("30-ask routing set: seconds added per task", "s", "lower", "v0.8"),
    "first_action_plan_on_s": ("Time to first action, planning on (median)", "s", "lower", "v0.8"),
    "first_action_plan_off_s": ("Time to first action, planning off (median)", "s", "lower", "v0.8"),
    "first_action_added_s": ("Time to first action: added by planning (median)", "s", "lower", "v0.8"),
    "multistep10_plan_on": ("10 multi-step asks finished right, planning on", "", "higher", "v0.8"),
    "multistep10_plan_off": ("10 multi-step asks finished right, planning off", "", "higher", "v0.8"),
    "nownote_tokens": ("Right-now note: tokens added per ask", "tokens", "lower", "v0.8"),
    "nownote_added_s": ("Right-now note: seconds added per ask", "s", "lower", "v0.8"),
}
# Which hook is expected to feed each v0.8 measure (for "aios-bench measures" and the not-measured lines).
HOOK_FOR = {
    "notes20_right": "notes20", "notes20_found": "notes20",
    "routing30_right": "routing30", "routing30_added_s": "routing30",
    "first_action_plan_on_s": "first_action", "first_action_plan_off_s": "first_action",
    "first_action_added_s": "first_action",
    "multistep10_plan_on": "multistep10", "multistep10_plan_off": "multistep10",
    "nownote_tokens": "nownote", "nownote_added_s": "nownote",
}


def say(*a):
    print(*a, flush=True)


def src_dir():
    if os.environ.get("AIOS_SRC"):
        return os.environ["AIOS_SRC"]
    return os.path.dirname(os.path.dirname(HERE)) if os.path.isfile(os.path.join(HERE, "compare.py")) else "/opt/aios"


def ok(mid, value, **kw):
    d = {"id": mid, "status": "ok", "value": value}
    d.update({k: v for k, v in kw.items() if v is not None})
    return d


def skipped(mid, why, **kw):
    d = {"id": mid, "status": "skipped", "detail": why}
    d.update(kw)
    return d


def failed(mid, why, **kw):
    d = {"id": mid, "status": "failed", "detail": why}
    d.update(kw)
    return d


def run(cmd, timeout=60, env=None):
    """(exit code, output) of a command; (None, reason) when it can't start."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except FileNotFoundError:
        return None, f"{cmd[0]} isn't installed"
    except subprocess.TimeoutExpired:
        return None, f"{cmd[0]} didn't finish within {timeout} s"
    except OSError as ex:
        return None, str(ex)


# ---------------------------------------------------------------- start-up time
def duration_s(text):
    """'1min 2.345s', '345ms', '2.5s', '1h 2min' -> seconds (None if nothing matches)."""
    units = {"h": 3600, "min": 60, "s": 1, "ms": 0.001, "us": 1e-6}
    parts = re.findall(r"([\d.]+)\s*(h|min|ms|us|s)\b", text)
    return round(sum(float(n) * units[u] for n, u in parts), 3) if parts else None


def parse_analyze(text):
    """systemd-analyze output -> {"total": s, "kernel": s, ..., "graphical": s} (empty when start-up isn't finished)."""
    out = {}
    m = re.search(r"Startup finished in (.+?)=\s*([^\n]+)", text)
    if not m:
        return out
    for amount, part in re.findall(r"((?:[\d.]+\s*(?:h|min|ms|us|s)\s*)+)\((\w+)\)", m.group(1)):
        out[part] = duration_s(amount)
    out["total"] = duration_s(m.group(2))
    g = re.search(r"graphical\.target reached after (.+?) in userspace", text)
    if g:
        out["graphical"] = duration_s(g.group(1))
    return out


def measure_boot():
    rc, text = run(["systemd-analyze"], timeout=30)
    if rc is None:
        return [skipped("boot_time_s", text), skipped("boot_graphical_s", text)]
    parts = parse_analyze(text)
    if not parts.get("total"):
        why = text.strip().splitlines()[0] if text.strip() else "systemd-analyze gave no start-up time"
        if "not yet finished" in text:
            why = "start-up isn't finished yet (systemd-analyze); run aios-bench again in a minute"
        return [skipped("boot_time_s", why), skipped("boot_graphical_s", why)]
    blame = []
    rc2, text2 = run(["systemd-analyze", "blame", "--no-pager"], timeout=30)
    if rc2 == 0:
        for line in text2.strip().splitlines()[:5]:
            s = line.strip().rsplit(None, 1)
            if len(s) == 2:
                blame.append({"unit": s[1], "s": duration_s(s[0])})
    res = [ok("boot_time_s", parts["total"], parts={k: v for k, v in parts.items() if k != "total"},
              detail=" + ".join(f"{v:g} s {k}" for k, v in parts.items() if k not in ("total", "graphical")),
              slowest=blame or None)]
    if parts.get("graphical") is not None:
        res.append(ok("boot_graphical_s", parts["graphical"]))
    else:
        res.append(skipped("boot_graphical_s", "systemd-analyze didn't say when graphical.target was reached"))
    return res


# ---------------------------------------------------------------- memory
def meminfo():
    d = {}
    try:
        with open(os.path.join(PROC, "meminfo")) as f:
            for line in f:
                k, v = line.split(":", 1)
                d[k] = int(v.split()[0]) * 1024
    except OSError:
        pass
    return d


def proc_kb(pid, field):
    try:
        with open(os.path.join(PROC, str(pid), "status")) as f:
            for line in f:
                if line.startswith(field + ":"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


def llama_pids(port=None):
    """Processes that are a llama-server (or the stand-in), optionally the one on `port`."""
    pids = []
    try:
        entries = os.listdir(PROC)
    except OSError:
        entries = []
    for p in entries:
        if not p.isdigit() or int(p) == os.getpid():
            continue
        try:
            with open(os.path.join(PROC, p, "cmdline"), "rb") as f:
                args = f.read().split(b"\0")
        except OSError:
            continue
        cmd = b" ".join(args).decode("utf-8", "replace")
        if "llama-server" not in cmd and "fake_llama.py" not in cmd:
            continue
        if port is not None and not re.search(rf"--port {port}(\s|$)", cmd):
            continue
        pids.append(int(p))
    return pids


def measure_idle():
    """Memory in use at idle without a model: MemTotal minus MemAvailable. v0.8.2 (bug BN-1): when a model is already
    loaded (--running), only its private memory (RssAnon + RssShmem) is left out. The model file itself is mapped, so
    its pages are file cache that MemAvailable already counts as free; leaving out its whole VmRSS subtracted it twice
    and the figure went negative. If the figure still isn't believable, it isn't measured instead of shown wrong."""
    mi = meminfo()
    if not mi.get("MemTotal") or "MemAvailable" not in mi:
        return skipped("idle_ram_mb", "/proc/meminfo can't be read")
    used = mi["MemTotal"] - mi["MemAvailable"]
    pids = llama_pids()
    private = sum(proc_kb(p, "RssAnon") + proc_kb(p, "RssShmem") for p in pids)
    if pids and not private:            # an old kernel without RssAnon: fall back to all of it, checked below
        private = sum(proc_kb(p, "VmRSS") for p in pids)
    try:
        uptime = float(open(os.path.join(PROC, "uptime")).read().split()[0])
    except (OSError, ValueError, IndexError):
        uptime = None
    parts = {"used_mb": round(used / MB), "model_private_mb": round(private / MB), "total_mb": round(mi["MemTotal"] / MB),
             "uptime_s": round(uptime) if uptime is not None else None, "model_loaded": bool(pids)}
    idle = used - private
    if pids and idle < 256 * MB:
        return skipped("idle_ram_mb", f"a model is already loaded, so idle memory wasn't measured ({used / MB:.0f} MB in "
                       f"use with it). For the idle figure, run aios-bench without --running before the model loads, or "
                       f"stop Svareon's model first", parts=parts)
    detail = f"{used / MB:.0f} MB in use of {mi['MemTotal'] / MB:.0f} MB"
    if pids:
        detail += (f"; a model was loaded: its private memory ({private / MB:.0f} MB) is left out, its mapped file is "
                   f"cache, so this is an estimate")
    if uptime is not None and uptime < 240:
        detail += f"; measured {uptime:.0f} s after start-up (v0.7 measured 3 minutes after the desk appeared)"
    return ok("idle_ram_mb", round(idle / MB), unit="MB", detail=detail, estimate=bool(pids) or None, parts=parts)


# ---------------------------------------------------------------- the installed disk's boot screen (bug BS-1)
def measure_bootscreen(src, root="/"):
    if os.path.isdir(os.path.join(root, "run/live/medium/live")):
        return skipped("bootscreen_problems", "this is the live system; the check is for a disk installed from it")
    cfg = os.path.join(root, "boot/grub/grub.cfg")
    if not os.path.isfile(cfg):
        return skipped("bootscreen_problems", "no /boot/grub/grub.cfg here")
    # v0.8.2 (bug BN-2): the boot menu file is root-only on Ubuntu 24.04. Without root every check of it would fail
    # and count as a problem, so the measure says it needs sudo instead of a count.
    if not os.access(cfg, os.R_OK):
        return skipped("bootscreen_problems", "needs sudo: the boot menu (/boot/grub/grub.cfg) can only be read as root. "
                       "Run  sudo /opt/aios/bin/aios-bench --only bootscreen  (the full path, because sudo doesn't use "
                       "your PATH; the result is saved in your Documents)", needs_sudo=True)
    helper = "/opt/aios/bin/aios-install-boot"
    if not os.path.isfile(helper):
        helper = os.path.join(src, "overlay", "opt", "aios", "bin", "aios-install-boot")
    if not os.path.isfile(helper):
        return skipped("bootscreen_problems", "aios-install-boot isn't here")
    kver = platform.release()
    env = dict(os.environ, LSINITRAMFS="lsinitramfs")
    rc, text = run(["bash", helper, "check", root, kver], timeout=120, env=env)
    if rc is None:
        return failed("bootscreen_problems", text)
    lines = [ln[len("Boot screen: "):] for ln in text.splitlines() if ln.startswith("Boot screen: ")]
    if any("can only be read as root" in ln for ln in lines):
        return skipped("bootscreen_problems", "needs sudo: run  sudo /opt/aios/bin/aios-bench --only bootscreen", needs_sudo=True)
    if lines and all("couldn't be read" in ln for ln in lines) and not os.access(os.path.join(root, f"boot/initrd.img-{kver}"), os.R_OK):
        return skipped("bootscreen_problems", "the start-up files can only be read as root: run  sudo /opt/aios/bin/aios-bench --only bootscreen",
                       needs_sudo=True)
    return ok("bootscreen_problems", len(lines), detail="; ".join(lines) or "boot menu theme, Safe graphics and start-up files all present")


# ---------------------------------------------------------------- guard and policy suites
SUITES = {"guard": ("guard_tests", "run-guard-test.sh"), "policy": ("policy_tests", "run-policy-test.sh")}


def measure_suite(name, src, port, timeout):
    mid, script = SUITES[name]
    path = os.path.join(src, "tests", script)
    if not os.path.isfile(path):
        return skipped(mid, f"{script} isn't in {os.path.join(src, 'tests')}")
    env = dict(os.environ, AIOS_SRC=src, AIOS_TEST_PORT=str(port))
    t0 = time.time()
    rc, text = run(["bash", path], timeout=timeout, env=env)
    if rc is None:
        return failed(mid, text)
    m = re.findall(r"RESULT (\d+)/(\d+) passed", text)
    if not m:
        # v0.8.2 (bug GT-1): a suite that stopped before its RESULT line didn't run its checks: that isn't "failed"
        d = failed(mid, "couldn't run: the suite stopped before its RESULT line: "
                   + " ".join(text.strip().splitlines()[-3:])[:300])
        d["status"] = "not_run"
        return d
    n, tot = int(m[-1][0]), int(m[-1][1])
    bad = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("FAIL ")][:10]
    return ok(mid, n, total=tot, secs=round(time.time() - t0, 1),
              detail=("failed: " + "; ".join(bad)) if bad else f"all {tot} passed")


# ---------------------------------------------------------------- the model: load, speed, task success
class Model:
    """The test llama-server: our own (mode 'own') or Svareon's running one (mode 'running')."""

    def __init__(self):
        self.mode, self.port, self.server, self.info, self.why = "none", None, None, {}, ""

    def url(self):
        return f"http://127.0.0.1:{self.port}" if self.port else ""

    def stop(self):
        if self.server:
            self.server.stop()
            self.server = None


def model_measures_skipped(why):
    return [skipped(m, why) for m in ("model_ram_mb", "model_load_s", "gen_tps", "prompt_tps", "task_success")]


def start_model(a, compare, mod, results):
    """Start (or pick) the model; adds model_load_s and fills results. Returns a Model."""
    m = Model()
    if not os.path.isfile(mod.LLAMA_BIN):
        m.why = f"llama-server isn't at {mod.LLAMA_BIN}"
        return m
    installed = compare.installed_models(mod)
    rt = compare.os_runtime() or {}
    settings = {"threads": a.threads or rt.get("threads") or max(1, min(os.cpu_count() or 2, 8)),
                # v0.8.2: Svareon's own default when its service isn't running (16,384; 8,192 below the 8 GB floor)
                "ctx": a.ctx or rt.get("ctx") or mod.enginetune.context_size(None, mod.mem_total_bytes()),
                "gpu": bool(rt["gpu"]) if "gpu" in rt else bool(mod.gpu.driver_version())}
    running = llama_pids(mod.LLAMA_PORT)
    use_running = a.running
    path = label = None
    if not use_running:
        try:
            path, label = compare.find_model(a.model, mod, installed)
        except ValueError as ex:
            if running:
                use_running, m.why = True, str(ex)
            else:
                m.why = str(ex)
                return m
    if not use_running:
        draft = None if a.no_draft else mod.draft_for(path, installed)
        need = os.path.getsize(path) + (os.path.getsize(draft) if draft else 0) + 1024 ** 3
        free = mod.mem_available_bytes()
        if free and need > free and not a.force:
            if running:
                use_running = True
                m.why = (f"not enough free memory for a second copy of the model ({need / 1024 ** 3:.1f} GB needed, "
                         f"{free / 1024 ** 3:.1f} GB free), so Svareon's loaded model was measured and the load time "
                         f"wasn't; to measure it, run  pkill -f 'llama-server.*--port {mod.LLAMA_PORT}'  first")
            else:
                m.why = f"not enough free memory: the model needs about {need / 1024 ** 3:.1f} GB, {free / 1024 ** 3:.1f} GB is free (add --force to try)"
                return m
    if use_running:
        if not running:
            m.why = m.why or f"no llama-server is running on port {mod.LLAMA_PORT}"
            return m
        m.mode, m.port = "running", mod.LLAMA_PORT
        m.pid = running[0]
        m.info = {"name": rt.get("name") or "the model Svareon has loaded", "file": "", "mode": "running",
                  "threads": settings["threads"], "ctx": settings["ctx"], "gpu": settings["gpu"]}
        results.append(skipped("model_load_s", m.why or "measured Svareon's running model (--running), which was already loaded"))
        return m
    port = a.port
    while not compare.port_free(port) and port < a.port + 20:
        port += 1
    args = mod.llama_args(path, port, settings["ctx"], settings["threads"], draft, settings["gpu"])
    args += os.environ.get("AIOS_LLAMA_ARGS", "").split()
    log_dir = os.path.expanduser("~/.local/state")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "aios-bench-llama.log")
    with open(log_path, "a") as f:
        f.write(f"\n==== {time.strftime('%F %T')} {label}: {' '.join(args)}\n")
    say(f"Loading {label} ({os.path.basename(path)}, {os.path.getsize(path) / 1024 ** 3:.1f} GB) on port {port}")
    srv = compare.Server(args, port, log_path)
    secs, err = srv.start(a.load_timeout)
    m.info = {"name": label, "file": os.path.basename(path), "size_mb": round(os.path.getsize(path) / MB),
              "draft": os.path.basename(draft) if draft else "", "mode": "own",
              "threads": settings["threads"], "ctx": settings["ctx"], "gpu": settings["gpu"]}
    if err:
        srv.stop()
        m.why = err
        results.append(failed("model_load_s", err))
        return m
    m.mode, m.port, m.server, m.pid = "own", port, srv, srv.proc.pid
    results.append(ok("model_load_s", round(secs, 2), unit="s"))
    say(f"  loaded in {secs:.1f} s")
    return m


def run_tasks(a, compare, run_eval, mod, model, results):
    tools = mod.TOOLS
    system = mod.SYSTEM_PROMPT.format(date=time.strftime("%A %d %B %Y"), home=os.path.expanduser("~"))
    sets = os.path.dirname(os.path.abspath(compare.__file__))   # the ask set that comes with this Svareon
    cases = json.load(open(os.path.join(sets, "cases.json")))["cases"]
    scenarios = json.load(open(os.path.join(sets, "multistep.json")))["scenarios"]
    if a.quick:
        cases, scenarios = cases[:5], scenarios[:2]
    speed = compare.Speed()
    single = multi = 0
    fails = []
    for i, c in enumerate(cases, 1):
        try:
            text, calls, secs = compare.ask(model.port, run_eval.build_messages(c, system), tools, a.timeout, 400, speed)
            why = run_eval.score(c, text, calls, tools)
        except Exception as ex:  # noqa: BLE001
            secs, why = 0.0, [f"error: {ex}"]
        single += not why
        if why:
            fails.append(f"{c['id']}: {'; '.join(why)}")
        say(f"  ask {i}/{len(cases)} {'PASS' if not why else 'FAIL'} {c['id']} ({secs:.1f} s)")
    for i, sc in enumerate(scenarios, 1):
        t0 = time.time()
        try:
            calls, ended, text, _rep = compare.run_scenario(model.port, sc, tools, system, a.timeout, speed)
            why = compare.score_multi(sc, calls, ended, text)
        except Exception as ex:  # noqa: BLE001
            why = [f"error: {ex}"]
        multi += not why
        if why:
            fails.append(f"{sc['id']}: {'; '.join(why)}")
        say(f"  multi-step {i}/{len(scenarios)} {'PASS' if not why else 'FAIL'} {sc['id']} ({time.time() - t0:.1f} s)")
    total = len(cases) + len(scenarios)
    results.append(ok("task_success", single + multi, total=total,
                      parts={"single": [single, len(cases)], "multi": [multi, len(scenarios)]},
                      detail=f"{single}/{len(cases)} single-step, {multi}/{len(scenarios)} multi-step"
                             + (("; failed: " + " | ".join(fails[:8]))[:600] if fails else "")))
    gen, pr = speed.gen_tps(), speed.prompt_tps()
    results.append(ok("gen_tps", round(gen, 2), unit="tok/s") if gen else skipped("gen_tps", "llama-server sent no timings"))
    results.append(ok("prompt_tps", round(pr, 2), unit="tok/s") if pr else skipped("prompt_tps", "llama-server sent no timings"))
    rss = proc_kb(model.pid, "VmHWM") if model.mode == "own" else proc_kb(model.pid, "VmRSS")
    results.append(ok("model_ram_mb", round(rss / MB), unit="MB",
                      detail="peak of the test llama-server" if model.mode == "own" else "Svareon's running llama-server, now")
                   if rss else skipped("model_ram_mb", "llama-server's memory couldn't be read"))


# ---------------------------------------------------------------- hooks and feeds
def clean_measure(d, source):
    """A hook's measure, checked: needs an id; value a number (or null with a status); keeps the known fields."""
    if not isinstance(d, dict) or not re.fullmatch(r"[a-z0-9_]{1,60}", str(d.get("id", ""))):
        return None
    out = {"id": d["id"], "source": source}
    st = d.get("status", "ok")
    out["status"] = st if st in ("ok", "skipped", "failed") else "ok"
    for k in ("value", "total"):
        v = d.get(k)
        if v is not None:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                return {"id": d["id"], "source": source, "status": "failed", "detail": f"{k} isn't a number"}
            out[k] = v
    if out["status"] == "ok" and "value" not in out:
        return {"id": d["id"], "source": source, "status": "failed", "detail": "no value"}
    for k in ("unit", "title", "better", "detail"):
        if isinstance(d.get(k), str):
            out[k] = d[k][:600]
    if out.get("better") not in (None, "lower", "higher"):
        out.pop("better")
    if isinstance(d.get("parts"), dict) and len(json.dumps(d["parts"])) <= 4000:
        out["parts"] = d["parts"]
    return out


def parse_hook_output(text, source):
    try:
        data = json.loads(text)
    except ValueError:
        # the last line may be the JSON, after progress lines
        lines = [ln for ln in text.strip().splitlines() if ln.strip().startswith(("{", "["))]
        try:
            data = json.loads(lines[-1]) if lines else None
        except ValueError:
            data = None
    if data is None:
        return None
    items = data.get("measures") if isinstance(data, dict) and "measures" in data else data
    items = items if isinstance(items, list) else [items]
    return [x for x in (clean_measure(d, source) for d in items) if x]


def hook_files(d):
    if not d or not os.path.isdir(d):
        return []
    out = []
    for n in sorted(os.listdir(d)):
        p = os.path.join(d, n)
        if n.startswith((".", "_")) or n.endswith((".md", ".json", ".txt", ".pyc")) or not os.path.isfile(p):
            continue
        if os.access(p, os.X_OK) or n.endswith(".py"):
            out.append(p)
    return out


def run_hooks(a, src, model, standin, results):
    d = a.hooks or os.path.join(src, "tests", "bench.d")
    files = hook_files(d)
    if not files:
        return
    env = dict(os.environ, AIOS_SRC=src, AIOS_BENCH_MODEL_URL=model.url(), AIOS_BENCH_STANDIN="1" if standin else "0",
               AIOS_BENCH_PORT_BASE=str(a.port + 10), AIOS_BENCH_TIMEOUT=str(a.timeout),
               PYTHONPATH=HERE + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else ""))
    for p in files:
        name = os.path.splitext(os.path.basename(p))[0]
        if a.only and name not in a.only and "hooks" not in a.only:
            continue
        if name in a.skip:
            continue
        say(f"Hook {name}")
        cmd = [sys.executable, p] if p.endswith(".py") and not os.access(p, os.X_OK) else [p]
        t0 = time.time()
        rc, text = run(cmd, timeout=a.hook_timeout, env=env)
        got = parse_hook_output(text, f"hook:{name}") if rc is not None else None
        if rc is None or rc != 0 or not got:
            why = text if rc is None else (f"exit code {rc}: " if rc else "printed no measures: ") + \
                " ".join(text.strip().splitlines()[-3:])[:300]
            results.append(failed(f"hook_{re.sub(r'[^a-z0-9_]', '_', name.lower())[:50]}", why, source=f"hook:{name}"))
            say(f"  failed: {why}")
            continue
        for m in got:
            m.setdefault("secs", round(time.time() - t0, 1))
            results.append(m)
            say(f"  {m['id']}: {fmt_value(m)}")


def read_feeds(paths, results):
    for p in paths:
        try:
            got = parse_hook_output(open(p).read(), f"feed:{os.path.basename(p)}")
        except OSError as ex:
            got, why = None, str(ex)
        else:
            why = "no measures in it"
        if not got:
            results.append(failed(f"feed_{re.sub(r'[^a-z0-9_]', '_', os.path.basename(p).lower())[:50]}", why))
            continue
        results.extend(got)


# ---------------------------------------------------------------- the machine
def machine():
    mi = meminfo()
    drivers = set()
    try:
        for c in os.listdir("/sys/class/drm"):
            link = f"/sys/class/drm/{c}/device/driver"
            if re.fullmatch(r"card\d+", c) and os.path.islink(link):
                drivers.add(os.path.basename(os.readlink(link)))
    except OSError:
        pass
    rc, virt = run(["systemd-detect-virt"], timeout=10)
    return {"arch": platform.machine(), "cpus": os.cpu_count(), "ram_mb": round(mi.get("MemTotal", 0) / MB),
            "kernel": platform.release(), "virt": virt.strip() if rc is not None else "",
            "display_drivers": sorted(drivers), "firmware": "UEFI" if os.path.isdir("/sys/firmware/efi") else "BIOS",
            "live": os.path.isdir("/run/live/medium/live")}


def version(src):
    for p in (os.path.join(src, "VERSION"), "/opt/aios/VERSION"):
        try:
            return open(p).read().strip()
        except OSError:
            pass
    return "?"


# ---------------------------------------------------------------- where results go
def invoking_user():
    """(name, home, uid, gid) of the person who ran sudo, or None when this isn't root under sudo."""
    name = os.environ.get("SUDO_USER")
    if os.geteuid() != 0 or not name or name == "root":
        return None
    try:
        import pwd
        pw = pwd.getpwnam(name)
    except (ImportError, KeyError):
        return None
    return pw.pw_name, pw.pw_dir, pw.pw_uid, pw.pw_gid


def user_documents():
    """~/Documents of the person running this; under sudo, of the person who ran sudo, not root's (v0.8.2, BN-2)."""
    u = invoking_user()
    return os.path.join(u[1] if u else os.path.expanduser("~"), "Documents")


def give_to_user(path):
    """Under sudo, a saved result (and a Documents folder made for it) belongs to the person who ran sudo."""
    u = invoking_user()
    if not u:
        return
    docs = os.path.join(u[1], "Documents")
    for p in (docs, path):
        try:
            if p == path or os.stat(p).st_uid == 0:
                os.chown(p, u[2], u[3])
        except OSError:
            pass


# ---------------------------------------------------------------- run
def cmd_run(a):
    src = src_dir()
    ver = version(src)
    label = a.label or f"v{ver}"
    results = []
    want = lambda k: (not a.only or k in a.only) and k not in a.skip  # noqa: E731
    say(f"aios-bench {label}: Svareon {ver} on {platform.machine()}")
    if want("boot"):
        say("Start-up time")
        results.extend(measure_boot())
    if want("idle"):
        say("Memory at idle")
        results.append(measure_idle())
    if want("bootscreen"):
        results.append(measure_bootscreen(src))
    model = Model()
    standin = False
    if want("model") or want("tasks") or want("hooks"):
        import compare  # noqa: E402  (loads aiosd's pieces, run_eval and toolcheck)
        import run_eval  # noqa: E402
        mod = compare.load_aiosd()
        standin = "fake_llama" in mod.LLAMA_BIN or "standin" in os.environ.get("AIOS_BENCH_FLAGS", "")
        model = start_model(a, compare, mod, results)
        try:
            if model.port and (want("model") or want("tasks")):
                say("Ask set (task success and speed)")
                run_tasks(a, compare, run_eval, mod, model, results)
            elif not model.port:
                have = {r["id"] for r in results}
                results.extend(m for m in model_measures_skipped(model.why) if m["id"] not in have)
            if want("hooks"):
                run_hooks(a, src, model, standin, results)
        finally:
            model.stop()
    for f in a.feed:
        say(f"Feed {f}")
    read_feeds(a.feed, results)
    for name in a.suites:
        if name not in SUITES:
            results.append(failed(f"{name}_tests", f"no suite named {name} (known: {', '.join(SUITES)})"))
            continue
        if want(name):
            say(f"{name.capitalize()} tests (a few minutes)")
            results.append(measure_suite(name, src, a.suite_port + 20 * list(SUITES).index(name), a.suite_timeout))
    measures = {}
    for r in results:
        rid = r.pop("id")
        known = MEASURES.get(rid)
        if known:
            r.setdefault("title", known[0])
            if known[1]:
                r.setdefault("unit", known[1])
            r.setdefault("better", known[2])
        r.setdefault("source", "built-in")
        measures[rid] = r
    for rid, (title, unit, better, group) in MEASURES.items():
        if group == "v0.8" and rid not in measures:
            measures[rid] = {"status": "missing", "title": title, "better": better,
                             "detail": f"no result: the {HOOK_FOR.get(rid, '?')} hook wasn't in tests/bench.d and no --feed gave it"}
    doc = {"tool": "aios-bench", "schema": SCHEMA, "label": label, "version": ver,
           "when": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "machine": machine(), "model": model.info, "standin_model": standin, "measures": measures}
    out = a.out or os.path.join(user_documents(), f"aios-bench-{label}-{datetime.datetime.now().strftime('%Y%m%d-%H%M')}.json")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")
    give_to_user(out)
    say("")
    say(table([doc]))
    say("")
    say(f"Saved: {out}")
    say("Compare two runs with:  aios-bench compare <older.json> <newer.json>")
    return 0


# ---------------------------------------------------------------- compare
def fmt_num(v):
    if v is None:
        return "?"
    if isinstance(v, float) and not v.is_integer():
        return f"{v:.2f}" if abs(v) < 10 else f"{v:.1f}"
    return f"{int(v)}"


def fmt_value(m):
    if not m or m.get("status") != "ok":
        st = (m or {}).get("status", "missing")
        return {"missing": "not measured", "skipped": "skipped", "failed": "failed", "not_run": "couldn't run"}.get(st, st)
    if m.get("total") is not None:
        return f"{fmt_num(m['value'])}/{fmt_num(m['total'])}"
    unit = m.get("unit", "")
    return f"{fmt_num(m['value'])} {unit}".strip()


def share(m):
    if m.get("total"):
        return m["value"] / m["total"]
    return m["value"]


def change(old, new, better):
    if not old or not new or old.get("status") != "ok" or new.get("status") != "ok":
        return ""
    a, b = share(old), share(new)
    if new.get("total") is not None and old.get("total") is not None:
        d = new["value"] - old["value"]
        txt = f"{d:+g}" + ("" if new["total"] == old["total"] else f" ({a:.0%} to {b:.0%})")
    else:
        d = b - a
        unit = new.get("unit", "")
        txt = f"{fmt_num(d) if d < 0 else '+' + fmt_num(d)} {unit}".strip()
        if a:
            txt += f" ({(b - a) / abs(a):+.0%})"
    if abs(b - a) < 1e-9:
        return "same"
    up = b > a
    word = "better" if (up and better == "higher") or (not up and better == "lower") else "worse"
    return f"{txt}, {word}" if better in ("lower", "higher") else txt


def order(docs):
    ids = [k for k in MEASURES if any(k in d["measures"] for d in docs)]
    extra = sorted({k for d in docs for k in d["measures"]} - set(ids))
    return ids + extra


def table(docs):
    """A Markdown table: one column per run; with two runs, a Change column (second against first)."""
    labels = [d.get("label", "?") for d in docs]
    head = "| Measure | " + " | ".join(labels) + (" | Change |" if len(docs) == 2 else " |")
    sep = "|---|" + "---|" * len(docs) + ("---|" if len(docs) == 2 else "")
    rows = [head, sep]
    notes = []
    for k in order(docs):
        ms = [d["measures"].get(k) for d in docs]
        first = next((m for m in ms if m), {})
        title = first.get("title") or MEASURES.get(k, (k,))[0]
        better = first.get("better") or (MEASURES[k][2] if k in MEASURES else "")
        cells = [fmt_value(m) for m in ms]
        row = f"| {title} | " + " | ".join(cells)
        if len(docs) == 2:
            row += " | " + change(ms[0], ms[1], better)
        rows.append(row + " |")
        for lab, m in zip(labels, ms):
            if m and m.get("status") in ("skipped", "failed", "not_run") and m.get("detail"):
                notes.append(f"- {title} ({lab}, {m['status']}): {m['detail']}")
    out = "\n".join(rows)
    meta = []
    for d in docs:
        mc, md = d.get("machine", {}), d.get("model", {}) or {}
        meta.append(f"- {d.get('label')}: Svareon {d.get('version')}, {d.get('when', '')}, {mc.get('arch', '?')}, "
                    f"{mc.get('cpus', '?')} CPUs, {mc.get('ram_mb', '?')} MB, {mc.get('firmware', '?')}"
                    f"{', ' + mc['virt'] if mc.get('virt') and mc['virt'] != 'none' else ''}"
                    f"{', display ' + '/'.join(mc['display_drivers']) if mc.get('display_drivers') else ''}"
                    f"; model {md.get('name', 'none')}{' (' + md['mode'] + ')' if md.get('mode') else ''}"
                    f"{', a stand-in' if d.get('standin_model') else ''}")
    out += "\n\n" + "\n".join(meta)
    if notes:
        out += "\n\nNotes:\n" + "\n".join(notes)
    return out


def load_doc(p):
    with open(p) as f:
        d = json.load(f)
    if d.get("tool") != "aios-bench" or not isinstance(d.get("measures"), dict):
        raise ValueError(f"{p} isn't an aios-bench result")
    return d


def cmd_compare(a):
    try:
        docs = [load_doc(p) for p in a.files]
    except (OSError, ValueError) as ex:
        say(f"Can't read it: {ex}")
        return 2
    text = f"# aios-bench: {' against '.join(d.get('label', '?') for d in reversed(docs))}\n\n" + table(docs) + "\n"
    if a.out:
        with open(a.out, "w") as f:
            f.write(text)
    say(text)
    if a.out:
        say(f"Saved: {a.out}")
    return 0


def cmd_measures(_a):
    say("Measures (id, what, better when):")
    for k, (title, unit, better, group) in MEASURES.items():
        src = f"hook {HOOK_FOR[k]}" if k in HOOK_FOR else "built-in"
        say(f"  {k:26} {title}{' (' + unit + ')' if unit else ''}; {better} is better; {src}")
    say("")
    say("A hook is an executable in tests/bench.d (or --hooks DIR) that prints JSON measures, or a file given")
    say("with --feed. See the top of tests/model-eval/bench.py and tests/model-eval/bench_hook.py.")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("run", "compare", "measures", "-h", "--help"):
        argv.insert(0, "run")
    ap = argparse.ArgumentParser(prog="aios-bench", description="Measure Svareon and compare two runs.")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="measure this computer (the default)")
    r.add_argument("--label", default="", help="name of this run in tables (default v<version>)")
    r.add_argument("--out", default="", help="JSON file (default ~/Documents/aios-bench-<label>-<time>.json)")
    r.add_argument("--model", default="qwen3.5-4b", help="catalogue id or .gguf path (default qwen3.5-4b)")
    r.add_argument("--running", action="store_true", help="measure Svareon's loaded model instead of starting one")
    r.add_argument("--force", action="store_true", help="start the test model even when free memory looks too small")
    r.add_argument("--no-draft", action="store_true", help="no draft model, even where Svareon would use one")
    r.add_argument("--port", type=int, default=7721, help="port for the test llama-server (hooks get port+10 to +19)")
    r.add_argument("--threads", type=int, default=0)
    r.add_argument("--ctx", type=int, default=0)
    r.add_argument("--timeout", type=int, default=300, help="seconds for one answer")
    r.add_argument("--load-timeout", type=int, default=900)
    r.add_argument("--quick", action="store_true", help="only 5 single-step asks and 2 multi-step tasks")
    r.add_argument("--only", default="", help="comma list of: boot,idle,bootscreen,model,tasks,hooks,guard,policy")
    r.add_argument("--skip", default="", help="comma list as for --only, or hook names")
    r.add_argument("--hooks", default="", help="hook folder (default <src>/tests/bench.d)")
    r.add_argument("--hook-timeout", type=int, default=3600)
    r.add_argument("--feed", action="append", default=[], help="JSON file of measures from another test run (repeat)")
    r.add_argument("--suites", default="guard", help="test suites to run: guard, policy, both (comma list) or none")
    r.add_argument("--suite-port", type=int, default=7740, help="first port for the suites (each uses about 5)")
    r.add_argument("--suite-timeout", type=int, default=1800)
    c = sub.add_parser("compare", help="a table of two (or more) saved runs, the older first")
    c.add_argument("files", nargs="+")
    c.add_argument("--out", default="", help="also save the table as Markdown")
    sub.add_parser("measures", help="list the measures and the hook format")
    a = ap.parse_args(argv)
    if a.cmd == "compare":
        return cmd_compare(a)
    if a.cmd == "measures":
        return cmd_measures(a)
    a.only = [x for x in a.only.split(",") if x]
    a.skip = [x for x in a.skip.split(",") if x]
    a.suites = [] if a.suites in ("", "none") else [x for x in a.suites.split(",") if x]
    return cmd_run(a)


if __name__ == "__main__":
    sys.exit(main())
