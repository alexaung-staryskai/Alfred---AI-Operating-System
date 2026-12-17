"""Svareon v0.8.2 (X8): the first-start speed check.

The first time a chat model starts on a computer (and again when you press "Run speed check again" in Settings ›
On-device AI), Svareon times the installed model a few ways and keeps the fastest that fits in memory:

  * no speed-up;
  * with the helper draft model (the 0.8B of the same family), only when it is installed and the computer has 12 GB of
    memory or more (A13), and kept only when it is at least 1.2 times faster;
  * with the model's own multi-token prediction (MTP) at 1, 2 and 3 tokens, only when the model file has an MTP part.
    llama.cpp (pinned 6f57741) runs MTP for Qwen3.5 with one MTP block, but only from the nextn tensors inside the
    model file; Svareon never downloads anything, so a file without them is skipped and the reason is shown.

Each run is short and bounded: the same fixed ask, a warm-up of 8 word-pieces and one timed answer of 64, at most
LOAD_TIMEOUT seconds to load and TOTAL_LIMIT for the whole check. Only models already installed are used. While it runs
the engine shows as loading and tasks wait their turn. The result is stored with a fingerprint of the model, the draft
model, the memory and the engine program; when any of them changes, it is checked again on the next start.

The choice is human-only: only the desk starts a check (POST /api/models/speedcheck is desk-only, sec08.py), "Faster
answers: Off" in Settings turns every speed-up off, and the prompt guard refuses and logs an ask to change any of it.

aiosd.py hooks: bind() with the engine helpers, plan() in Runtime.start, after_ready() when the engine is ready,
values() in GET /api/settings, route() for the two desk routes.

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import struct
import subprocess
import threading
import time
import traceback
import urllib.error
import urllib.request

import enginetune

KEY = "speed_check"
N_WARM = 8
N_TOKENS = 64
LOAD_TIMEOUT = 180
ANSWER_TIMEOUT = 120
TOTAL_LIMIT = 480             # tasks that wait for the engine give up after 600 s (aiosd.py chat)
GATE_WAIT = 300               # how long the check waits for a running answer to finish before it gives up
MESSAGES = [{"role": "system", "content": "You are a helpful assistant. Answer in plain English."},
            {"role": "user", "content": "Write a short paragraph on why a tidy desk helps people focus at work."}]

H = {}                        # the engine helpers from aiosd.py (bind)
STATE = {"running": False, "step": "", "n": 0, "of": 0}
_lock = threading.Lock()


def bind(**hooks):
    """aiosd.py: llama_args, draft_for, mem_total, llama_bin, port, display_name, data_dir."""
    H.update(hooks)


# ---------------------------------------------------------------- does the model file have an MTP part?
_SCALAR = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def _read(f, n):
    b = f.read(n)
    if len(b) != n:
        raise ValueError("the file ends early")
    return b


def _str(f):
    (n,) = struct.unpack("<Q", _read(f, 8))
    if n > 1 << 20:
        raise ValueError("a name in the file is too long")
    return _read(f, n).decode("utf-8", "replace")


def _skip_value(f, typ):
    if typ in _SCALAR:
        f.seek(_SCALAR[typ], 1)
    elif typ == 8:
        (n,) = struct.unpack("<Q", _read(f, 8))
        f.seek(n, 1)
    elif typ == 9:
        sub, n = struct.unpack("<IQ", _read(f, 12))
        if sub in _SCALAR:
            f.seek(_SCALAR[sub] * n, 1)
        elif sub == 8:
            for _ in range(n):
                (m,) = struct.unpack("<Q", _read(f, 8))
                f.seek(m, 1)
        else:
            raise ValueError("an unusual list in the file")
    else:
        raise ValueError(f"an unknown value type {typ}")


def gguf_mtp(path):
    """(True, "") when the model file carries a multi-token prediction part llama.cpp can use, else (False, why).
    The same test llama.cpp makes (common/speculative.cpp): a tensor blk.<block_count - 1>.nextn.eh_proj.weight."""
    try:
        with open(path, "rb") as f:
            if _read(f, 4) != b"GGUF":
                return False, "the model file isn't a GGUF file"
            (ver,) = struct.unpack("<I", _read(f, 4))
            if ver < 2:
                return False, "the model file is an old GGUF version"
            n_t, n_kv = struct.unpack("<QQ", _read(f, 16))
            arch, blocks, kv = "", None, {}
            for _ in range(n_kv):
                k = _str(f)
                (typ,) = struct.unpack("<I", _read(f, 4))
                if typ == 8 and k == "general.architecture":
                    arch = _str(f)
                elif typ in (4, 5, 10, 11) and k.endswith(".block_count"):
                    fmt = {4: "<I", 5: "<i", 10: "<Q", 11: "<q"}[typ]
                    kv[k] = struct.unpack(fmt, _read(f, struct.calcsize(fmt)))[0]
                else:
                    _skip_value(f, typ)
            blocks = kv.get(arch + ".block_count")
            if not arch or not blocks:
                return False, "the model file doesn't say how many layers it has"
            want = f"blk.{blocks - 1}.nextn.eh_proj.weight"
            for _ in range(min(n_t, 100000)):
                name = _str(f)
                (nd,) = struct.unpack("<I", _read(f, 4))
                f.seek(8 * nd + 4 + 8, 1)
                if name == want:
                    return True, ""
            return False, "this model file has no multi-token prediction part (Svareon doesn't download one)"
    except (OSError, ValueError, struct.error) as e:
        return False, f"the model file couldn't be read ({e})"


# ---------------------------------------------------------------- what to run with
def _size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


def _draft_candidate(svc, path):
    try:
        return H["draft_for"](path, svc.library.installed())
    except Exception:  # noqa: BLE001
        return None


def fingerprint(svc, path):
    """What the stored result depends on: the model, the draft model, the memory, the engine program, the GPU."""
    d = _draft_candidate(svc, path)
    lb = H["llama_bin"]()
    try:
        lm = int(os.path.getmtime(lb))
    except OSError:
        lm = 0
    return {"model": os.path.basename(path or ""), "size": _size(path), "draft": os.path.basename(d) if d else "",
            "draft_size": _size(d) if d else 0, "ram_gib": round(H["mem_total"]() / enginetune.GIB, 1),
            "engine": [_size(lb), lm], "gpu": bool(getattr(svc.runtime, "gpu", False))}


def stored(svc):
    v = svc.store.setting(KEY)
    return v if isinstance(v, dict) else None


def matching(svc, path):
    r = stored(svc)
    return r if r and r.get("fp") == fingerprint(svc, path) else None


def _speedups_off(svc):
    return svc.store.setting("draft", "auto") == "off"


def plan(svc, path):
    """{"id", "draft", "mtp", "why"} for Runtime.start."""
    want = svc.store.setting("draft", "auto")
    if want == "off":
        return {"id": "off", "draft": None, "mtp": 0, "why": "Faster answers is Off in Settings"}
    if want not in ("auto", None, "") and os.path.isfile(str(want)) and want != path:
        return {"id": "draft", "draft": want, "mtp": 0, "why": "the draft model you chose"}
    r = matching(svc, path)
    if r:
        c = r.get("chosen") or "off"
        if c == "draft":
            d = _draft_candidate(svc, path)
            if d:
                return {"id": "draft", "draft": d, "mtp": 0, "why": "the speed check"}
        elif c.startswith("mtp"):
            return {"id": c, "draft": None, "mtp": int(c[3:] or 0), "why": "the speed check"}
        return {"id": "off", "draft": None, "mtp": 0, "why": "the speed check"}
    d = _draft_candidate(svc, path)          # not checked yet: A13's rule alone (12 GB or more)
    return {"id": "draft" if d else "off", "draft": d, "mtp": 0, "why": "not checked yet"}


def candidates(svc, path):
    """([{"id", "label", "draft", "mtp"}], [{"id", "label", "why"}]): what the check runs, and what it skips."""
    run = [{"id": "off", "label": "no speed-up", "draft": None, "mtp": 0}]
    skip = []
    d = _draft_candidate(svc, path)
    if d:
        run.append({"id": "draft", "label": "the helper draft model", "draft": d, "mtp": 0})
    elif not enginetune.draft_allowed(H["mem_total"]()):
        skip.append({"id": "draft", "label": "the helper draft model", "why": "this computer has less than 12 GB of memory"})
    else:
        skip.append({"id": "draft", "label": "the helper draft model", "why": "no draft model of the same family is installed"})
    ok, why = gguf_mtp(path)
    if ok:
        run += [{"id": f"mtp{n}", "label": f"multi-token prediction, {n} token{'s' if n > 1 else ''}", "draft": None,
                 "mtp": n} for n in (1, 2, 3)]
    else:
        skip.append({"id": "mtp", "label": "multi-token prediction", "why": why})
    return run, skip


def auto_on():
    """The automatic first-start check. Off in the throw-away test services unless a test turns it on."""
    if os.environ.get("AIOS_TEST_MODE") == "1":
        return os.environ.get("AIOS_SPEEDCHECK_AUTO") == "1"
    return os.environ.get("AIOS_SPEEDCHECK_AUTO", "1") != "0"


_TRIED = set()                # fingerprints this service already checked by itself (never twice in one run)


def after_ready(svc, path):
    """Runtime: the engine is ready. Start the check when this model was never checked on this computer."""
    if STATE["running"] or getattr(svc.runtime, "checking", False) or not auto_on() or _speedups_off(svc) \
            or matching(svc, path):
        return False
    try:
        fp = json.dumps(fingerprint(svc, path), sort_keys=True)
        if fp in _TRIED:
            return False
        _TRIED.add(fp)
        return start(svc, "first start")[0]
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return False


# ---------------------------------------------------------------- the check itself
class _Holder:
    """Holds the model gate (one model user at a time) while the check runs, like a task would."""
    cancelled = False
    paused = False


def start(svc, why):
    """(True, "") when the check started, else (False, plain reason)."""
    rt = svc.runtime
    with _lock:
        if STATE["running"]:
            return False, "The speed check is already running."
        if not rt.model_path or not os.path.isfile(rt.model_path):
            return False, "No chat model is loaded, so there is nothing to time."
        if not os.path.isfile(H["llama_bin"]()):
            return False, "The program that runs the AI model is missing."
        STATE.update(running=True, step="Waiting for the AI to finish its current answer", n=0, of=0, why=why)
    threading.Thread(target=_run_safe, args=(svc, rt.model_path, why), daemon=True).start()
    return True, ""


def _run_safe(svc, path, why):
    try:
        run(svc, path, why)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    finally:
        STATE.update(running=False, step="")


def _post(port, body, timeout):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _peak_mb(pid):
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmHWM:"):
                    return round(int(line.split()[1]) / 1024)
    except (OSError, ValueError):
        pass
    return 0


def _stop(proc):
    import signal
    if proc and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            try:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass


def _popen(args, port, log_path, **kw):
    """Start a timed engine the way the service starts its own: through enginelife.popen when that module is there
    (it stops the engine when the service is gone), else a plain Popen."""
    try:
        import enginelife
    except ImportError:
        enginelife = None
    if enginelife is not None and hasattr(enginelife, "popen"):
        return enginelife.popen(args, port, log_path, **kw)
    return subprocess.Popen(args, **kw)


def _tail(path, n=3):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 3000))
            lines = [x for x in f.read().decode("utf-8", "replace").strip().splitlines() if not x.startswith("====")]
            return " ".join(lines[-n:])[:400]
    except OSError:
        return ""


def measure(svc, path, c, deadline):
    """Start the engine with candidate `c`, time one answer, stop it. A result dict (ok False with why on failure)."""
    rt = svc.runtime
    port = H["port"]()
    args = H["llama_args"](path, port, rt.ctx(), rt.threads(), c["draft"], bool(getattr(rt, "gpu", False)), c["mtp"])
    args += os.environ.get("AIOS_LLAMA_ARGS", "").split()
    out = {"id": c["id"], "label": c["label"], "ok": False}
    with open(rt.log_path, "ab") as logf:
        logf.write(f"\n==== speed check: {c['label']}\n".encode())
        logf.flush()
        with rt.lock:
            if not rt.checking:
                out["why"] = "stopped: the model was changed"
                return out
            proc = _popen(args, port, rt.log_path, stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)
            rt.proc = proc            # so a shutdown stops it
    try:
        t0 = time.time()
        while True:
            if proc.poll() is not None:
                out["why"] = "the engine didn't start this way"
                out["detail"] = _tail(rt.log_path) or f"exit code {proc.returncode}"      # for the log, not Settings
                return out
            if time.time() - t0 > LOAD_TIMEOUT or time.time() > deadline:
                out["why"] = "it took too long to load"
                return out
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.25)
        out["load_s"] = round(time.time() - t0, 1)
        body = {"messages": MESSAGES, "stream": False, "temperature": 0.6, "top_p": 0.95, "seed": 7,
                "chat_template_kwargs": {"enable_thinking": False}, "cache_prompt": False,
                "id_slot": enginetune.TASK_SLOT}
        _post(port, dict(body, max_tokens=N_WARM), ANSWER_TIMEOUT)
        t1 = time.time()
        d = _post(port, dict(body, max_tokens=N_TOKENS), ANSWER_TIMEOUT)
        el = time.time() - t1
        tm = d.get("timings") or {}
        tps = tm.get("predicted_per_second")
        if not tps:
            n = tm.get("predicted_n") or (d.get("usage") or {}).get("completion_tokens") or 0
            tps = n / el if n and el > 0 else 0
        out.update(ok=bool(tps), tps=round(float(tps or 0), 1), peak_mb=_peak_mb(proc.pid))
        if tm.get("draft_n"):
            out["accepted"] = f"{tm.get('draft_n_accepted', 0)}/{tm['draft_n']}"
        if not tps:
            out["why"] = "the engine gave no timing"
        return out
    except (urllib.error.URLError, OSError, ValueError) as e:
        out["why"] = "the timed answer failed"
        out["detail"] = str(e)[:300]
        return out
    finally:
        with rt.lock:
            if rt.proc is proc:
                rt.proc = None
        _stop(proc)


def choose(results, mem_total):
    """The id to keep: the fastest result that fits in memory and beats no speed-up by its kind's margin."""
    base = next((r for r in results if r["id"] == "off" and r.get("ok")), None)
    if not base:
        return "off", "no speed-up couldn't be timed, so nothing is used"
    best, why = base, ""
    for r in results:
        if r["id"] == "off" or not r.get("ok"):
            continue
        gain = enginetune.DRAFT_MIN_GAIN if r["id"] == "draft" else enginetune.MTP_MIN_GAIN
        r["x"] = round(r["tps"] / base["tps"], 2) if base["tps"] else 0
        fits = r.get("peak_mb", 0) * 1024 * 1024 + enginetune.HEADROOM <= mem_total
        if not fits:
            r["why"] = "too big for this computer's memory"
        elif r["x"] < gain:
            r["why"] = f"{r['x']}x is under the {gain}x it must reach"
        elif r["tps"] > best["tps"]:
            best = r
    return best["id"], why


def run(svc, path, why):
    rt = svc.runtime
    holder = _Holder()
    timer = threading.Timer(GATE_WAIT, lambda: setattr(holder, "cancelled", True))
    timer.start()
    got = svc.model_gate.acquire(holder)
    timer.cancel()
    if not got:
        _note(svc, "The speed check didn't run: the AI was busy for too long. Try again from Settings.")
        return
    try:
        if rt.model_path != path:
            return
        cands, skipped = candidates(svc, path)
        with rt.lock:
            rt.stop()
            rt.model_path = path
            rt.status, rt.error, rt.checking = "loading", "", True
        deadline = time.time() + TOTAL_LIMIT
        results = []
        mtp_failed = ""
        STATE.update(of=len(cands))
        for i, c in enumerate(cands):
            STATE.update(n=i + 1, step=f"Timing the model: {c['label']} ({i + 1} of {len(cands)})")
            if not rt.checking:
                break
            if time.time() > deadline:
                results.append({"id": c["id"], "label": c["label"], "ok": False, "why": "the check ran out of time"})
                continue
            if c["mtp"] and mtp_failed:
                results.append({"id": c["id"], "label": c["label"], "ok": False, "why": mtp_failed})
                continue
            r = measure(svc, path, c, deadline)
            if c["mtp"] and not r.get("ok"):
                mtp_failed = r.get("why", "")
            results.append(r)
        if not rt.checking:          # the person loaded another model meanwhile: that load wins
            return
        chosen, note = choose(results, H["mem_total"]())
        res = {"fp": fingerprint(svc, path), "when": time.time(), "chosen": chosen, "results": results,
               "skipped": skipped, "why": why, "note": note, "model": H["display_name"](path)}
        svc.store.set_setting(KEY, res)
        c = next((r for r in results if r["id"] == chosen), None)
        try:
            svc.actions.add(None, "model.speedcheck", ("Speed check: kept " + (c["label"] if c else "no speed-up") +
                            (f" ({c['tps']} word-pieces a second)" if c and c.get("tps") else ""))[:300],
                            json.dumps(results)[:3000], how="you (Settings)" if why == "you" else "Svareon (first start)")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    finally:
        with rt.lock:
            was = rt.checking
            rt.checking = False
        if was and rt.model_path == path:
            rt.start(path)            # with the stored choice (plan)
        svc.model_gate.release(holder)


def _note(svc, text):
    try:
        svc.actions.add(None, "model.speedcheck", text[:300], "", how="Svareon")
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- Settings
def line(svc, path):
    """The read-only line under Faster answers, and a short second line on what wasn't kept."""
    if STATE["running"]:
        return STATE["step"] or "The speed check is running.", ""
    r = stored(svc)
    if not r:
        return "Not checked yet. Svareon times the model the first time it starts.", ""
    when = time.strftime("%d %b", time.localtime(r.get("when") or 0)).lstrip("0")
    res = {x["id"]: x for x in r.get("results") or []}
    c = res.get(r.get("chosen") or "off") or {}
    base = res.get("off") or {}
    if c.get("id") and c["id"] != "off":
        first = (f"Fastest here: {c['label']}, {c.get('tps')} word-pieces a second "
                 f"({c.get('x', '?')}x no speed-up). Checked {when}.")
    elif base.get("ok"):
        first = f"Fastest here: no speed-up, {base.get('tps')} word-pieces a second. Checked {when}."
    else:
        first = f"The speed check couldn't time the model ({base.get('why') or 'no answer'}). Checked {when}."
    rest = []
    for x in r.get("results") or []:
        if x["id"] == r.get("chosen") or x["id"] == "off" or not x.get("why"):
            continue
        if x["id"].startswith("mtp") and not x.get("ok"):         # one line for MTP that couldn't run at all
            t = f"multi-token prediction: {x['why']}"
        else:
            t = f"{x['label']}: {x['why']}"
        if t not in rest:
            rest.append(t)
    rest += [f"{x['label']}: {x['why']}" for x in r.get("skipped") or []]
    if path and r.get("fp") != fingerprint(svc, path):
        rest.insert(0, "This was for another model or computer setup; it is checked again on the next start.")
    if _speedups_off(svc):
        rest.insert(0, "Faster answers is Off, so no speed-up is used.")
    return first, " · ".join(rest)[:400]


def values(svc):
    """What GET /api/settings adds."""
    path = svc.runtime.model_path
    first, more = line(svc, path)
    r = stored(svc) or {}
    return {"speed_check": {"running": STATE["running"], "line": first, "more": more,
                            "chosen": r.get("chosen") or "", "when": r.get("when") or 0,
                            "can_run": bool(path) and not STATE["running"]}}


def route(h, svc, method, p):
    """GET /api/models/speedcheck (what Settings shows) and POST (run it again; desk only, sec08.py)."""
    if p != "/api/models/speedcheck":
        return False
    if method == "GET":
        h.send(200, dict(values(svc)["speed_check"], result=stored(svc)))
        return True
    if method == "POST":
        ok, why = start(svc, "you")
        if ok:
            _note(svc, "Started the speed check from Settings")
        h.send(200 if ok else 409, dict(values(svc)["speed_check"], ok=ok, error=why))
        return True
    return False
