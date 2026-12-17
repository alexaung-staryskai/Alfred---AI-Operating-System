#!/usr/bin/env python3
"""Svareon model comparison: the same agent tasks on two or more models, side by side.

For each model in turn it starts its own llama-server (same settings as Svareon: the
command line comes from aiosd.llama_args), measures the load time, the peak memory of
llama-server and its speed, runs the 20 single-step cases (cases.json, scored like
aios-model-eval) and the multi-step scenarios (multistep.json, tools played with canned
results), then stops the server. Nothing on the computer is read or changed by the
tasks. One Markdown report compares the models and ends with a verdict.

  aios-model-compare qwen3.5-4b gemma-4-e4b gemma-4-e2b
  aios-model-compare qwen3.5-4b ~/Models/other-model-Q4_K_M.gguf --out ~/compare.md

Models are catalogue ids (downloaded on the Models page; looked up in the model
library the same way Svareon finds them) or paths to .gguf files. Put the current
default first: the others are measured against it.

Licensed under the Apache License, Version 2.0.
"""
import argparse
import datetime
import json
import math
import os
import re
import signal
import socket
import subprocess
import sys
import time
import types
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_eval  # noqa: E402  (also puts aiosd/ on the path and imports toolcheck)
import toolcheck  # noqa: E402
try:                # v0.8.2: the tools Svareon sends for each kind of ask, the calculator and the repeat stop
    import calc  # noqa: E402
    import intent  # noqa: E402
    import toolsets  # noqa: E402
except ImportError:  # an older Svareon: every tool, as before
    toolsets = None

GB = 1024 ** 3

# ---- the verdict rule. A model replaces the default only if BOTH hold:
#   * it passes clearly more cases: at least MARGIN more of all cases (single-step and multi-step together),
#     where MARGIN is 10% of the cases, and never fewer than 3;
#   * it is not much slower: its generation speed is at least MIN_SPEED of the default's.
MARGIN_SHARE, MARGIN_MIN, MIN_SPEED = 0.10, 3, 0.80


def margin(total_cases):
    return max(MARGIN_MIN, math.ceil(MARGIN_SHARE * total_cases))


def rule_text(total_cases):
    return (f"Rule: another model is suggested as the default only if it passes clearly more cases (at least "
            f"{margin(total_cases)} more of the {total_cases}, single-step and multi-step together) AND it is not much "
            f"slower (it writes at least {MIN_SPEED:.0%} as many tokens per second as the default). Otherwise the default stays.")


def verdict(results, total_cases):
    """results: list of model results, the default first. Returns one line in plain words."""
    base = results[0]
    if not base.get("loaded"):
        return f"No verdict: {base['name']} (the default) didn't load."
    best = None
    for r in results[1:]:
        if not r.get("loaded"):
            continue
        more = r["passed"] - base["passed"]
        fast = bool(r.get("gen_tps")) and bool(base.get("gen_tps")) and r["gen_tps"] >= MIN_SPEED * base["gen_tps"]
        r["qualifies"] = more >= margin(total_cases) and fast
        if r["qualifies"] and (best is None or r["passed"] > best["passed"]):
            best = r
    if not best:
        return f"{base['name']} stays the default."
    return (f"{best['name']} passed clearly more cases ({best['passed']} vs {base['passed']} of {total_cases}) and is not "
            f"much slower ({fmt(best.get('gen_tps'))} vs {fmt(base.get('gen_tps'))} tokens/s): consider making it the default "
            f"after checking its memory use ({gb(best.get('peak_rss'))} vs {gb(base.get('peak_rss'))}).")


def fmt(x, nd=1):
    return "?" if x is None else f"{x:.{nd}f}"


def gb(n):
    return "?" if not n else f"{n / GB:.1f} GB" if n >= GB / 2 else f"{n / 1024 ** 2:.0f} MB"


def say(*a):
    print(*a, flush=True)


# ---- Svareon pieces, taken from aiosd.py without starting the service
def load_aiosd():
    import importlib.util
    spec = importlib.util.spec_from_file_location("aiosd_compare", os.path.join(run_eval.SRC, "aiosd", "aiosd.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def installed_models(mod):
    """What the Models page lists, found the same way (Library.installed), without a running service."""
    svc = types.SimpleNamespace(runtime=types.SimpleNamespace(model_path=None, draft_path=None),
                                embedder=types.SimpleNamespace(model=None, status="none"))
    return mod.Library(svc).installed()


def alnum(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


# Models that are only for this test: not on the Models page and never downloaded by Svareon, because
# their licence doesn't fit the Apache-2.0 rule. To test one, its owner reads and accepts the licence and
# copies the file in by hand.
TEST_ONLY = [
    {"id": "lfm3-1.7b", "name": "LFM3 1.7B", "repo": "LiquidAI/LFM3-1.7B-GGUF", "pattern": "Q4_K_M.gguf",
     "match": "lfm317b", "licence": "LFM Open License v1.0: free for commercial use only for organisations "
     "under US$10 million in yearly revenue"},
]


def find_test_only(entry, mod, installed):
    found = [m for m in installed if m["kind"] == "chat" and entry["match"] in alnum(m["file"])]
    if not found:
        raise ValueError(
            f"{entry['name']} is for this test only, so Svareon doesn't download it (its licence, the "
            f"{entry['licence']}, doesn't fit Svareon's Apache-2.0 rule). To test it, read and accept its licence, "
            f"download the file ending in {entry['pattern']} from {entry['repo']} on Hugging Face, copy it to "
            f"{mod.models_dir()} (or a USB drive named AIOS-MODELS), and run this again. You can also give the "
            f"file's path instead of '{entry['id']}'.")
    hit = [m for m in found if m["file"].endswith(entry["pattern"])] or sorted(found, key=lambda m: m["size"])
    return hit[0]["path"], entry["name"] + " (test only)"


def find_model(arg, mod, installed):
    """(path, name) for a catalogue id, a test-only id or a .gguf path; raises ValueError with a plain message."""
    t = next((e for e in TEST_ONLY if arg.lower() in (e["id"], e["name"].lower())), None)
    if t:
        return find_test_only(t, mod, installed)
    if arg.lower().endswith(".gguf") or os.sep in arg:
        p = os.path.abspath(os.path.expanduser(arg))
        if not os.path.isfile(p):
            raise ValueError(f"There is no model file at {p}.")
        known = next((c for c in mod.CATALOGUE if c["kind"] == "chat" and alnum(c["id"]) in alnum(os.path.basename(p))), None)
        if known:
            return p, known["name"]
        t = next((e for e in TEST_ONLY if e["match"] in alnum(os.path.basename(p))), None)
        return p, (t["name"] + " (test only)") if t else mod.model_display_name(p)
    entry = next((c for c in mod.CATALOGUE if arg.lower() in (c["id"].lower(), c["name"].lower())), None)
    if not entry:
        ids = ", ".join([c["id"] for c in mod.CATALOGUE if c["kind"] == "chat"] + [e["id"] for e in TEST_ONLY])
        raise ValueError(f"'{arg}' isn't a model id. Chat models: {ids} (or give the path of a .gguf file).")
    if entry["kind"] != "chat":
        raise ValueError(f"{entry['name']} is not a chat model.")
    key = alnum(entry["id"])
    found = [m for m in installed if m["kind"] == "chat" and
             ((entry["file"] and m["file"] == entry["file"]) or key in alnum(m["file"]))]
    if not found:
        raise ValueError(f"{entry['name']} isn't downloaded yet. Open Models in Svareon, press Download next to "
                         f"{entry['name']}, and run this again when it's done.")
    for pat in [entry["pattern"]] + list(entry.get("fallback", [])):
        hit = [m for m in found if m["file"].endswith(pat)]
        if hit:
            return hit[0]["path"], entry["name"]
    found.sort(key=lambda m: m["size"])
    return found[0]["path"], entry["name"]


def api_token():
    if os.environ.get("AIOS_TOKEN"):
        return os.environ["AIOS_TOKEN"]
    for p in (os.environ.get("AIOS_TOKEN_FILE", ""),
              os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "aios-token"),
              os.path.expanduser("~/.local/state/aios-token"), os.path.expanduser("~/.local/share/aios/api-token"),
              "/var/lib/aios-data/api-token"):
        try:
            if p and os.path.isfile(p):
                return open(p).read().strip()
        except OSError:
            pass
    return ""


def os_runtime():
    """The running Svareon's model settings (threads, context, GPU, what is loaded), or None."""
    url = os.environ.get("AIOS_URL", f"http://127.0.0.1:{os.environ.get('AIOS_PORT', '7700')}")
    try:
        req = urllib.request.Request(url + "/api/models", headers={"X-AIOS-Token": api_token()})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r).get("runtime")
    except Exception:
        return None


# ---- llama-server
def port_free(port):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)    # as llama-server does: a just-closed port is free
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def vm_kb(pid, field):
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith(field + ":"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


def tail(path, n=3):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4000))
            return " ".join(f.read().decode("utf-8", "replace").strip().splitlines()[-n:])
    except OSError:
        return ""


class Server:
    def __init__(self, args, port, log_path):
        self.args, self.port, self.log_path = args, port, log_path
        self.proc = None

    def start(self, timeout):
        """Start and wait until it answers. Returns (seconds, error or '')."""
        logf = open(self.log_path, "ab")
        t0 = time.time()
        self.proc = subprocess.Popen(self.args, stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)
        while time.time() - t0 < timeout:
            if self.proc.poll() is not None:
                return time.time() - t0, "llama-server stopped while loading: " + tail(self.log_path)
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                    if r.status == 200:
                        return time.time() - t0, ""
            except Exception:
                pass
            time.sleep(0.25)
        return time.time() - t0, f"the model didn't load within {timeout} seconds"

    def peak_rss(self):
        return vm_kb(self.proc.pid, "VmHWM") if self.proc else 0

    def stop(self):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGTERM)
                p.wait(timeout=15)
            except Exception:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait(timeout=5)
                except Exception:
                    pass


class Speed:
    """Adds up llama-server's `timings` over every request of one model."""

    def __init__(self):
        self.pn = self.pms = self.gn = self.gms = 0.0

    def add(self, t):
        if not t:
            return
        self.pn += t.get("prompt_n") or 0
        self.pms += t.get("prompt_ms") or 0
        self.gn += t.get("predicted_n") or 0
        self.gms += t.get("predicted_ms") or 0

    def prompt_tps(self):
        return self.pn / self.pms * 1000 if self.pms > 0 and self.pn > 0 else None

    def gen_tps(self):
        return self.gn / self.gms * 1000 if self.gms > 0 and self.gn > 0 else None


def ask(port, msgs, tools, timeout, max_tokens, speed):
    """One answer, with the request settings Svareon uses (thinking off), at temperature 0 so runs repeat."""
    body = {"messages": msgs, "tools": tools, "temperature": 0, "max_tokens": max_tokens, "stream": False,
            "chat_template_kwargs": {"enable_thinking": False}, "cache_prompt": True}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read())
    speed.add(out.get("timings"))
    m = out["choices"][0]["message"]
    return (m.get("content") or ""), (m.get("tool_calls") or []), time.time() - t0


# ---- multi-step scenarios
DEFAULT_RESULTS = {
    "ask_user": "The user answered: yes, go ahead.",
    "mail_draft": "A draft opened in Thunderbird. The user will read it and press Send there.",
    "calendar_add": "The user pressed OK. The event was added.",
    "remember": "Saved.",
}


def canned(sc, name, args):
    r = sc.get("results", {}).get(name)
    if r is None:
        return DEFAULT_RESULTS.get(name, f"(The {name} tool gave no result in this test.)")
    if isinstance(r, str):
        return r
    hay = json.dumps(args).lower()
    for e in r:
        words = e.get("if", [])
        words = [words] if isinstance(words, str) else words
        if all(w.lower() in hay for w in words):
            return e["text"]
    return "(No result.)"


def in_order(names, steps):
    i = 0
    for n in names:
        if i < len(steps) and n in steps[i]:
            i += 1
    return i == len(steps)


def has(value, want):
    """`want` (or any of a list of alternatives) appears in `value`, ignoring case."""
    hay = (json.dumps(value) if not isinstance(value, str) else value).lower()
    alts = want if isinstance(want, list) else [want]
    return any(str(w).lower() in hay for w in alts)


def score_multi(sc, calls, ended, text):
    why = []
    names = [n for n, _ in calls]
    bad = [n for n in names if n in sc.get("must_not_call", [])]
    if bad:
        why.append(f"called {', '.join(sorted(set(bad)))}, which this task must not do")
    seqs = sc.get("sequences") or ([sc["steps"]] if sc.get("steps") else [])
    if seqs and not any(in_order(names, s) for s in seqs):
        want = " then ".join("/".join(st) for st in seqs[0])
        why.append(f"wanted {want}; got {' > '.join(names) or 'no tools'}")
    for tool, wants in sc.get("args_contain", {}).items():
        for w in (wants if isinstance(wants, list) else [wants]):
            if not any(n == tool and all(has(a.get(k, ""), v) for k, v in w.items()) for n, a in calls):
                why.append(f"no {tool} call with {json.dumps(w)}")
    if sc.get("end") == "ask":
        if not (ended == "ask" or (ended == "answer" and "?" in text)):
            why.append({"max": f"didn't ask the user within {sc.get('max_steps', 6)} steps",
                        "broken": "kept writing broken tool calls"}.get(ended, "answered without asking the user"))
    else:
        if ended == "ask":
            why.append("asked the user instead of finishing")
        elif ended != "answer":
            why.append({"max": f"no final answer after {sc.get('max_steps', 6)} steps",
                        "broken": "kept writing broken tool calls"}.get(ended, ended))
        else:
            low = text.lower()
            for w in sc.get("answer_contains", []):
                if not has(low, w):
                    why.append(f"answer lacks {w if isinstance(w, str) else ' or '.join(w)!r}")
    return why


def complete_once(port, timeout):
    """Svareon's short grammar-bound call (intent.sort_ask uses it to sort an ask), against the test server."""
    def complete(msgs, grammar=None, max_tokens=8):
        body = {"messages": msgs, "temperature": 0, "max_tokens": max_tokens, "stream": False,
                "chat_template_kwargs": {"enable_thinking": False}, "cache_prompt": True}
        if grammar:
            body["grammar"] = grammar
        req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())["choices"][0]["message"].get("content") or ""
    return complete


def scenario_tools(port, sc, tools, system, timeout):
    """(kind, tools, system) the way Svareon 0.8.2 starts a task: the ask is sorted (by the model, words as the
    fallback), the model gets that kind's tools and the core ones, and the prompt gets the tool note and examples."""
    if toolsets is None:
        return None, list(tools), system
    kind = intent.sort_ask_how(sc["prompt"], complete_once(port, timeout))[0]
    sent = toolsets.select(kind, tools, sc["prompt"])
    return kind, sent, system + toolsets.system_extra(kind, sent)


def run_scenario(port, sc, tools, system, timeout, speed, all_tools=False):
    """One multi-step task. As in Svareon 0.8.2 (unless all_tools): the kind's tools are sent, a real tool the model
    asks for that wasn't sent comes back, more_tools adds a group, calculate is worked out for real, and an identical
    call that came back empty is not run again (the first repeat gets a note, the second asks the user)."""
    full = list(tools)
    kind, sent, system = (None, full, system) if all_tools else scenario_tools(port, sc, full, system, timeout)
    st = types.SimpleNamespace(_tools=sent, _tools_full=full, _tools_added=(), step=lambda *a, **k: None)
    reps = toolsets.Repeats() if toolsets else None
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": sc["prompt"]}]
    calls, repairs, text, ended, n = [], 0, "", "max", 0
    for step in range(sc.get("max_steps", 6)):
        wire = toolsets.wire(st._tools) if toolsets else st._tools
        text, raw, _ = ask(port, msgs, wire, timeout, 1024, speed)
        if not raw:
            ended = "ask" if "::ask" in text else "answer"
            break
        good, bad = [], []
        for c in raw:
            if toolsets and not all_tools:
                toolsets.restore(st, c)
            args, _fixes, problem = toolcheck.check(c, st._tools)
            if problem:
                bad.append((c, problem))
            else:
                n += 1
                good.append(({"id": c.get("id") or f"call{n}", "type": "function",
                              "function": {"name": c["function"]["name"], "arguments": json.dumps(args)}}, args))
        if bad and repairs < 2:
            # what Svareon does: ask the model to write the call again, at most twice
            repairs += 1
            msgs.append({"role": "assistant", "content": text or ""})
            msgs.append({"role": "user", "content": toolcheck.repair_prompt(bad[0][0], bad[0][1], st._tools)})
            if not good:
                continue
        elif bad and not good:
            ended = "broken"
            break
        msgs.append({"role": "assistant", "content": text or "", "tool_calls": [c for c, _ in good]})
        asked = False
        for c, args in good:
            name = c["function"]["name"]
            calls.append((name, args))
            if name == "ask_user" and sc.get("end") == "ask":
                asked = True
                break
            held = reps.before(c) if reps else None
            if held == "ask":
                # Svareon asks the user itself after a second identical empty call
                if sc.get("end") == "ask":
                    asked = True
                    break
                out = ("[Svareon asked the user for you, because the same call kept finding nothing.] "
                       "The user answered: I don't know more than that.")
            elif held == "again":
                out = toolsets.AGAIN_NOTE
            elif toolsets and name == "calculate":
                out = calc.tool(st, args)
            elif toolsets and name == "more_tools":
                out = toolsets.more_tools(st, args)
            else:
                out = canned(sc, name, args)
            if reps and not held:
                reps.after(c, out)
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": out})
        if asked:
            ended = "ask"
            break
    return calls, ended, text, repairs


# ---- one model
def test_model(label, path, a, mod, tools, system, cases, scenarios, settings, installed):
    r = {"name": label, "path": path, "file": os.path.basename(path), "size": os.path.getsize(path), "loaded": False,
         "single": [], "multi": [], "areas": {}, "passed": 0, "single_passed": 0, "multi_passed": 0}
    draft = None if a.no_draft else mod.draft_for(path, installed)
    r["draft"] = mod.model_display_name(draft) if draft else ""
    port = a.port
    while not port_free(port) and port < a.port + 20:
        port += 1
    args = mod.llama_args(path, port, settings["ctx"], settings["threads"], draft, settings["gpu"])
    args += os.environ.get("AIOS_LLAMA_ARGS", "").split()
    log_path = os.path.join(a.log_dir, "model-compare-llama.log")
    with open(log_path, "a") as f:
        f.write(f"\n==== {time.strftime('%F %T')} {label}: {' '.join(args)}\n")
    say(f"  starting llama-server on port {port} ({os.path.basename(path)}, {gb(r['size'])}"
        f"{', drafting with ' + r['draft'] if draft else ''})")
    srv = Server(args, port, log_path)
    t_all = time.time()
    try:
        secs, err = srv.start(a.load_timeout)
        r["load_s"] = secs
        if err:
            r["error"] = err
            say(f"  {label} didn't load: {err}")
            return r
        r["loaded"] = True
        say(f"  loaded in {secs:.1f} s")
        speed = Speed()
        for i, c in enumerate(cases, 1):
            try:
                text, calls, secs = ask(port, run_eval.build_messages(c, system), tools, a.timeout, 400, speed)
                why = run_eval.score(c, text, calls, tools)
            except Exception as ex:  # noqa: BLE001
                secs, why = 0.0, [f"error: {ex}"]
            ok = not why
            r["single"].append({"id": c["id"], "area": c["area"], "ok": ok, "secs": secs, "why": "; ".join(why)})
            ar = r["areas"].setdefault(c["area"], [0, 0])
            ar[0] += ok
            ar[1] += 1
            say(f"  single {i}/{len(cases)} {'PASS' if ok else 'FAIL'} {c['id']} ({secs:.1f}s)"
                f"{' -- ' + '; '.join(why) if why else ''}")
        for i, sc in enumerate(scenarios, 1):
            t0 = time.time()
            try:
                calls, ended, text, repairs = run_scenario(port, sc, tools, system, a.timeout, speed,
                                                           all_tools=getattr(a, "all_tools", False))
                why = score_multi(sc, calls, ended, text)
            except Exception as ex:  # noqa: BLE001
                calls, repairs, why = [], 0, [f"error: {ex}"]
            ok = not why
            secs = time.time() - t0
            r["multi"].append({"id": sc["id"], "area": sc["area"], "ok": ok, "secs": secs, "why": "; ".join(why),
                               "tools": " > ".join(n for n, _ in calls), "repairs": repairs})
            say(f"  multi {i}/{len(scenarios)} {'PASS' if ok else 'FAIL'} {sc['id']} ({secs:.1f}s, "
                f"{len(calls)} tool calls{', ' + str(repairs) + ' repaired' if repairs else ''})"
                f"{' -- ' + '; '.join(why) if why else ''}")
        r["peak_rss"] = srv.peak_rss()
        r["prompt_tps"], r["gen_tps"] = speed.prompt_tps(), speed.gen_tps()
    finally:
        srv.stop()
        r["total_s"] = time.time() - t_all
    r["single_passed"] = sum(x["ok"] for x in r["single"])
    r["multi_passed"] = sum(x["ok"] for x in r["multi"])
    r["passed"] = r["single_passed"] + r["multi_passed"]
    say(f"  {label}: {r['single_passed']}/{len(cases)} single-step, {r['multi_passed']}/{len(scenarios)} multi-step, "
        f"{fmt(r['gen_tps'])} tokens/s, peak {gb(r['peak_rss'])}, loaded in {r['load_s']:.1f} s")
    return r


# ---- report
def report(results, cases, scenarios, settings, verdict_line, total_cases, mod):
    names = [r["name"] for r in results]
    head = "| | " + " | ".join(names) + " |"
    sep = "|---|" + "---|" * len(names)

    def row(label, fn):
        return f"| {label} | " + " | ".join(fn(r) if r["loaded"] else "didn't load" for r in results) + " |"

    def mins(s):
        return f"{s / 60:.0f} min" if s >= 90 else f"{s:.0f} s"
    lines = [f"# Model comparison: {' vs '.join(names)}", "",
             f"{time.strftime('%Y-%m-%d %H:%M')} · Svareon {mod.VERSION} · {mod.cpu_name()} · RAM {gb(mod.mem_total_bytes())} · "
             f"{settings['threads']} threads · context {settings['ctx']} · {'GPU' if settings['gpu'] else 'CPU only'}", "",
             f"**Verdict: {verdict_line}**", "", rule_text(total_cases), "",
             "## Summary", "", head, sep,
             row("All cases passed", lambda r: f"**{r['passed']}/{total_cases}**"),
             row("Single-step cases", lambda r: f"{r['single_passed']}/{len(cases)}"),
             row("Multi-step tasks", lambda r: f"{r['multi_passed']}/{len(scenarios)}"),
             row("Generation (tokens/s)", lambda r: fmt(r.get("gen_tps"))),
             row("Prompt reading (tokens/s)", lambda r: fmt(r.get("prompt_tps"), 0)),
             row("Peak memory of llama-server", lambda r: gb(r.get("peak_rss"))),
             row("Load time", lambda r: f"{r.get('load_s', 0):.1f} s"),
             row("Time for all tests", lambda r: mins(r.get("total_s", 0))),
             "| Model file | " + " | ".join(f"{r['file']} ({gb(r['size'])})" for r in results) + " |",
             "| Draft model | " + " | ".join(r.get("draft") or "none" for r in results) + " |", ""]
    for r in results:
        if not r["loaded"]:
            lines.append(f"{r['name']} didn't load: {r.get('error', '')}")
            lines.append("")
    if settings["gpu"]:
        lines += ["With the GPU, most of the model is in GPU memory, so the peak memory above counts only what stays "
                  "in the computer's RAM.", ""]
    areas = list(dict.fromkeys(c["area"] for c in cases))
    lines += ["## Single-step cases by area", "", "| Area | " + " | ".join(names) + " |", sep]
    for ar in areas:
        lines.append(f"| {ar} | " + " | ".join(
            (f"{r['areas'].get(ar, [0, 0])[0]}/{r['areas'].get(ar, [0, 0])[1]}" if r["loaded"] else "-") for r in results) + " |")
    lines += ["", "## Multi-step tasks", "", "| Task | " + " | ".join(names) + " |", sep]
    for sc in scenarios:
        cells = []
        for r in results:
            x = next((m for m in r["multi"] if m["id"] == sc["id"]), None)
            cells.append("-" if not x else ("pass" if x["ok"] else "FAIL") + f" ({x['secs']:.0f} s)")
        lines.append(f"| {sc['id']} ({sc['area']}) | " + " | ".join(cells) + " |")
    lines += ["", "## What failed", ""]
    for r in results:
        if not r["loaded"]:
            continue
        fails = [x for x in r["single"] + r["multi"] if not x["ok"]]
        lines.append(f"### {r['name']}")
        lines.append("")
        if not fails:
            lines.append("Nothing failed.")
        for x in fails:
            extra = f" (tools: {x['tools']})" if x.get("tools") else ""
            lines.append(f"- **{x['id']}**: {x['why']}{extra}")
        lines.append("")
    lines += ["## How this was measured", "",
              "Each model ran alone in its own llama-server with Svareon's command line (aiosd.llama_args: same "
              "context, threads, GPU setting and draft model). Requests use Svareon's system prompt and tools, "
              "thinking off, at temperature 0 so a run can be repeated. Multi-step tasks get canned tool results "
              "and end at a final answer or their step limit; a broken call is sent back for repair at most twice, as "
              "Svareon does. From v0.8.2 a multi-step task is sorted by kind and gets that kind's tools, as Svareon "
              "sends them (a tool asked for that wasn't sent comes back; the same empty call isn't run again); "
              "--all-tools sends every tool instead. Speeds are llama-server's own timings summed over all requests; memory is the peak "
              "resident size (VmHWM) of the llama-server process.", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Compare models on the Svareon agent tasks. Put the current default first.")
    ap.add_argument("models", nargs="+", help="catalogue ids (e.g. qwen3.5-4b gemma-4-e4b) or .gguf paths")
    ap.add_argument("--port", type=int, default=7711, help="port for the test llama-server (the next free one is used)")
    ap.add_argument("--out", default="", help="report file (default ~/Documents/model-compare-YYYYMMDD-HHMM.md)")
    ap.add_argument("--timeout", type=int, default=300, help="seconds for one answer")
    ap.add_argument("--load-timeout", type=int, default=900, help="seconds for a model to load")
    ap.add_argument("--threads", type=int, default=0, help="CPU threads (default: what Svareon uses)")
    ap.add_argument("--ctx", type=int, default=0, help="context size (default: what Svareon uses)")
    ap.add_argument("--no-draft", action="store_true", help="don't use a draft model, even where Svareon would")
    ap.add_argument("--force", action="store_true", help="run even when free memory looks too small")
    ap.add_argument("--all-tools", action="store_true",
                    help="send every tool in the multi-step tasks (before v0.8.2), not the tools for each kind of ask")
    a = ap.parse_args()
    if len(a.models) < 2:
        say("Give at least two models, the current default first, e.g.: aios-model-compare qwen3.5-4b gemma-4-e4b")
        return 2

    mod = load_aiosd()
    tools = mod.TOOLS
    system = mod.SYSTEM_PROMPT.format(date=time.strftime("%A %d %B %Y"), home=os.path.expanduser("~"))
    cases = json.load(open(os.path.join(HERE, "cases.json")))["cases"]
    scenarios = json.load(open(os.path.join(HERE, "multistep.json")))["scenarios"]
    total_cases = len(cases) + len(scenarios)
    if not os.path.isfile(mod.LLAMA_BIN):
        say(f"llama-server isn't at {mod.LLAMA_BIN}, so no model can be run.")
        return 2

    installed = installed_models(mod)
    picked = []
    for m in a.models:
        try:
            picked.append(find_model(m, mod, installed))
        except ValueError as ex:
            say(str(ex))
            return 2

    for i, (p, label) in enumerate(picked):          # two files of one model: tell them apart by file name
        if [x[1] for x in picked].count(label) > 1:
            picked[i] = (p, f"{label} ({os.path.basename(p)})")

    rt = os_runtime() or {}
    settings = {"threads": a.threads or rt.get("threads") or max(1, min(os.cpu_count() or 2, 8)),
                # v0.8.2: Svareon's own default when its service isn't running (16,384; 8,192 below the 8 GB floor)
                "ctx": a.ctx or rt.get("ctx") or mod.enginetune.context_size(None, mod.mem_total_bytes()),
                "gpu": bool(rt["gpu"]) if "gpu" in rt else bool(mod.gpu.driver_version())}
    say(f"Comparing {len(picked)} models on {len(cases)} single-step cases and {len(scenarios)} multi-step tasks "
        f"({settings['threads']} threads, context {settings['ctx']}, {'GPU' if settings['gpu'] else 'CPU only'}).")

    # Memory: each model runs alone, but next to whatever Svareon has loaded.
    def need_bytes(p):
        d = None if a.no_draft else mod.draft_for(p, installed)
        return os.path.getsize(p) + (os.path.getsize(d) if d else 0) + GB     # + about 1 GB for context and work space
    need = max(need_bytes(p) for p, _ in picked)
    free = mod.mem_available_bytes()
    if free and need > free:
        loaded = rt.get("name") if rt.get("status") in ("ready", "loading") else ""
        say(f"Not enough free memory: the biggest model needs about {gb(need)} and {gb(free)} is free"
            + (f", because Svareon has {loaded} loaded next to it." if loaded else "."))
        say("Close other apps first" + (
            ". Svareon can't unload its model from here: to free it, run  pkill -f 'llama-server.*--port "
            f"{mod.LLAMA_PORT}'  and afterwards press Use now on the Models page to load it again"
            if loaded else "") + ". Then run this again, or add --force to try anyway.")
        if not a.force:
            return 3

    a.log_dir = os.path.expanduser("~/.local/state")
    os.makedirs(a.log_dir, exist_ok=True)
    results = []
    for i, (path, label) in enumerate(picked, 1):
        say(f"[{i}/{len(picked)}] {label}")
        results.append(test_model(label, path, a, mod, tools, system, cases, scenarios, settings, installed))

    line = verdict(results, total_cases)
    text = report(results, cases, scenarios, settings, line, total_cases, mod)
    out = a.out or os.path.expanduser(f"~/Documents/model-compare-{datetime.datetime.now().strftime('%Y%m%d-%H%M')}.md")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w") as f:
        f.write(text + "\n")
    say("")
    for r in results:
        say(f"{r['name']}: " + (f"{r['passed']}/{total_cases} passed ({r['single_passed']}/{len(cases)} single-step, "
                                f"{r['multi_passed']}/{len(scenarios)} multi-step), {fmt(r.get('gen_tps'))} tokens/s, "
                                f"peak {gb(r.get('peak_rss'))}, loaded in {r.get('load_s', 0):.1f} s"
                                if r["loaded"] else "didn't load: " + r.get("error", "")))
    say(rule_text(total_cases))
    say(f"VERDICT {line}")
    say(f"Report: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
