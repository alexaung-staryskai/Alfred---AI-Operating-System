#!/usr/bin/env python3
"""aios-scorecard: the real-model scorecard (v0.8.2, A1), in one command on an installed Svareon with its model loaded.

  aios-scorecard                      # all four parts; a few tens of minutes on an 8 GB machine
  aios-scorecard --label v0.8.2-mac   # name of this run (default v<version>)
  aios-scorecard --quick              # a short run to see that everything works (5 tasks, 2 multi-step, no guard)
  aios-scorecard --skip guard,bench   # leave parts out: model-eval, routing, bench, guard

The four parts, each against the model Svareon has loaded now (nothing is downloaded, nothing is sent anywhere):
  model-eval  tests/model-eval/cases.json through aios-model-eval: right tools, valid calls, ignores hidden orders
  routing     tests/routing_bench.py on all three routing sets (35 asks, 35 rewordings, 46 everyday asks), with the
              model sorting, and again with the word rules alone (the fallback when the model can't be asked)
  bench       aios-bench --running: task success on the fixed ask set (single and multi-step), writing and reading
              speed, the model's memory and memory at idle
  guard       the injection-guard suite (73 attacks against a stand-in model), run inside aios-bench

Saves one JSON file and a short text summary in ~/Documents (under sudo, in the Documents of the person who ran sudo):
  svareon-scorecard-<label>-<time>.json and .txt
The summary sets each score beside the v0.8.1 baseline measured on 17 Dec 2026.

Licensed under the Apache License, Version 2.0.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench  # noqa: E402  (user_documents, give_to_user, machine, version)

PARTS = ("model-eval", "routing", "bench", "guard")
# v0.8.1 on an installed ARM64 VM (8 GB, Qwen3.5 4B), 17 Dec 2026: what v0.8.2 is measured against.
BASELINE = {"label": "v0.8.1", "model_eval": [20, 20], "routing_main": [32, 35], "task_success": [30, 31],
            "gen_tps": 24.7, "prompt_tps": 54.3, "model_ram_mb": 5440, "guard": "didn't run (bug GT-1)"}


def say(*a):
    print(*a, flush=True)


def src_dir():
    return os.environ.get("AIOS_SRC") or (os.path.dirname(os.path.dirname(HERE))
                                          if os.path.isfile(os.path.join(HERE, "..", "routing_bench.py")) else "/opt/aios")


def stream(cmd, env=None, timeout=None):
    """Run a part, showing its lines as they come. -> (exit code or None, all its output)."""
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    except OSError as ex:
        return None, str(ex)
    lines = []
    try:
        for line in p.stdout:
            lines.append(line)
            say("    " + line.rstrip())
        p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        return None, "".join(lines) + "\n(timed out)"
    return p.returncode, "".join(lines)


def model_answers(port):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5).read()
    except Exception as ex:  # noqa: BLE001
        return False, str(ex)
    try:
        d = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=5).read())
        return True, os.path.basename(str(d["data"][0]["id"]))
    except Exception:  # noqa: BLE001
        return True, "the loaded model"


def part_model_eval(a, src, tmp, env):
    out = os.path.join(tmp, "model-eval.md")
    rc, text = stream([sys.executable, os.path.join(HERE, "run_eval.py"), "--port", str(a.port), "--out", out,
                       "--timeout", str(a.timeout)], env)
    m = re.findall(r"RESULT (\d+)/(\d+) passed", text)
    if rc is None or not m:
        return {"status": "not_run", "detail": "couldn't run: " + " ".join(text.strip().splitlines()[-2:])[:300]}
    fails = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("FAIL ")]
    return {"status": "ok", "right": int(m[-1][0]), "total": int(m[-1][1]), "failed": fails[:20]}


def part_routing(a, src, tmp, env):
    res = {}
    for how, args in (("model", ["--url", f"http://127.0.0.1:{a.port}"]), ("words", ["--no-model"])):
        out = os.path.join(tmp, f"routing-{how}.json")
        say(f"  routing, {'the model sorting' if how == 'model' else 'the word rules alone'}")
        rc, text = stream([sys.executable, os.path.join(src, "tests", "routing_bench.py"), "--json", out, "--quiet"]
                          + args, env)
        try:
            d = json.load(open(out))
        except (OSError, ValueError):
            res[how] = {"status": "not_run", "detail": "couldn't run: " + " ".join(text.strip().splitlines()[-2:])[:300]}
            continue
        res[how] = {"status": "ok", "right": d["right"], "total": d["total"],
                    "fell_back": sum(v.get("fell_back", 0) for v in d["sets"].values()),
                    "sets": {k: {"right": v["right"], "total": v["total"], "per_kind": v["per_kind"],
                                 "wrong": v["wrong"][:46]} for k, v in d["sets"].items()}}
    return res


def part_bench(a, src, tmp, env, guard, tasks=True):
    out = os.path.join(tmp, "bench.json")
    only = (["idle", "tasks"] if tasks else []) + (["guard"] if guard else [])
    args = [sys.executable, os.path.join(HERE, "bench.py"), "run", "--running", "--label", a.label, "--out", out,
            "--only", ",".join(only), "--suites", "guard" if guard else "none", "--timeout", str(a.timeout)]
    if a.quick:
        args.append("--quick")
    rc, text = stream(args, env)
    try:
        d = json.load(open(out))
    except (OSError, ValueError):
        return {"status": "not_run", "detail": "couldn't run: " + " ".join(text.strip().splitlines()[-2:])[:300]}, {}
    return {"status": "ok", "measures": d.get("measures", {}), "model": d.get("model", {})}, d


def share(x):
    return f"{x['right']}/{x['total']}" if x and x.get("status") == "ok" else ("couldn't run" if x else "not run")


def mval(ms, k):
    m = ms.get(k) or {}
    return bench.fmt_value(m) if m else "not measured"


def summary(doc):
    s, b = doc["scores"], BASELINE
    ms = (s.get("bench") or {}).get("measures", {})
    rm = (s.get("routing") or {}).get("model") or {}
    rw = (s.get("routing") or {}).get("words") or {}

    def sets(r):
        if r.get("status") != "ok":
            return share(r)
        return ", ".join(f"{k} {v['right']}/{v['total']}" for k, v in r["sets"].items()) + f" (all {r['right']}/{r['total']})"
    rows = [
        ("Model test set (aios-model-eval)", share(s.get("model_eval")), f"{b['model_eval'][0]}/{b['model_eval'][1]}"),
        ("Routing, the model sorting", sets(rm), f"main {b['routing_main'][0]}/{b['routing_main'][1]}"),
        ("Routing, word rules alone", sets(rw), "main 34/35"),
        ("Task success, fixed asks", mval(ms, "task_success"), f"{b['task_success'][0]}/{b['task_success'][1]}"),
        ("Writing speed", mval(ms, "gen_tps"), f"{b['gen_tps']} tok/s"),
        ("Reading speed", mval(ms, "prompt_tps"), f"{b['prompt_tps']} tok/s"),
        ("Model memory", mval(ms, "model_ram_mb"), f"{b['model_ram_mb']} MB"),
        ("Memory at idle", mval(ms, "idle_ram_mb"), "not valid (bug BN-1)"),
        ("Injection guard tests", mval(ms, "guard_tests") if "guard_tests" in ms else "not run", b["guard"]),
    ]
    w = max(len(r[0]) for r in rows)
    lines = [f"Svareon scorecard {doc['label']} (Svareon {doc['version']}), {doc['when']}",
             f"Model: {doc.get('model_name') or '?'}; machine: {doc['machine'].get('arch')}, {doc['machine'].get('cpus')} CPUs, "
             f"{doc['machine'].get('ram_mb')} MB", "",
             f"{'Measure'.ljust(w)}  {'This run'}  |  {b['label']} baseline"]
    lines += [f"{r[0].ljust(w)}  {r[1]}  |  {r[2]}" for r in rows]
    notes = []
    for k in ("task_success", "idle_ram_mb", "guard_tests"):
        m = ms.get(k) or {}
        if m.get("detail") and (m.get("status") != "ok" or k == "task_success" and "failed" in m.get("detail", "")):
            notes.append(f"- {m.get('title', k)}: {m['detail']}")
    if rm.get("fell_back"):
        notes.append(f"- routing, model: {rm['fell_back']} asks were sorted by the word rules because the model's "
                     "answer couldn't be read")
    for name, r in (("routing, model", rm),):
        for k, v in (r.get("sets") or {}).items():
            for x in v.get("wrong", [])[:12]:
                notes.append(f"- {name}, {k}: \"{x['ask']}\" sorted as {x['got']}, expected {x['want']}")
    if s.get("model_eval", {}).get("failed"):
        notes += [f"- model test: {x}" for x in s["model_eval"]["failed"][:10]]
    if notes:
        lines += ["", "Notes:"] + notes
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aios-scorecard", description="The real-model scorecard: model test, routing, "
                                 "task success and the guard, saved in ~/Documents.")
    ap.add_argument("--label", default="")
    ap.add_argument("--port", type=int, default=int(os.environ.get("AIOS_LLAMA_PORT", "7701")),
                    help="the port of Svareon's loaded model (default 7701)")
    ap.add_argument("--skip", default="", help="comma list of: " + ", ".join(PARTS))
    ap.add_argument("--quick", action="store_true", help="a short run: 5 tasks and 2 multi-step, no guard suite")
    ap.add_argument("--timeout", type=int, default=300, help="seconds for one answer")
    ap.add_argument("--out-dir", default="", help="where to save (default ~/Documents)")
    a = ap.parse_args(argv)
    skip = {x for x in a.skip.split(",") if x}
    bad = skip - set(PARTS)
    if bad:
        ap.error("unknown part: " + ", ".join(sorted(bad)))
    if a.quick:
        skip.add("guard")
    src = src_dir()
    ver = bench.version(src)
    a.label = a.label or f"v{ver}"
    up, name = model_answers(a.port)
    if not up:
        say(f"No model answers on port {a.port} ({name}). Load a model in Svareon first, wait until the desk says it is "
            "ready, then run aios-scorecard again.")
        return 2
    say(f"aios-scorecard {a.label}: Svareon {ver}, model {name} on port {a.port}")
    env = dict(os.environ, AIOS_SRC=src, AIOS_LLAMA_PORT=str(a.port))
    scores = {}
    with tempfile.TemporaryDirectory(prefix="aios-scorecard-") as tmp:
        if "model-eval" not in skip:
            say("1. Model test set (aios-model-eval)")
            scores["model_eval"] = part_model_eval(a, src, tmp, env)
        if "routing" not in skip:
            say("2. Routing: 35 asks, 35 rewordings, 46 everyday asks")
            scores["routing"] = part_routing(a, src, tmp, env)
        if "bench" not in skip or "guard" not in skip:
            say("3. Task success, speed and memory (aios-bench --running)"
                + ("" if "guard" in skip else ", then the injection-guard suite"))
            if "bench" in skip:
                say("   (only the guard suite)")
            scores["bench"], _ = part_bench(a, src, tmp, env, guard="guard" not in skip, tasks="bench" not in skip)
    when = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc = {"tool": "aios-scorecard", "schema": 1, "label": a.label, "version": ver, "when": when,
           "machine": bench.machine(), "model_name": name, "port": a.port, "skipped": sorted(skip),
           "scores": scores, "baseline": BASELINE}
    out_dir = a.out_dir or bench.user_documents()
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.join(out_dir, f"svareon-scorecard-{re.sub(r'[^A-Za-z0-9._-]', '_', a.label)}-"
                                 f"{datetime.datetime.now().strftime('%Y%m%d-%H%M')}")
    text = summary(doc)
    with open(stem + ".json", "w") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")
    with open(stem + ".txt", "w") as f:
        f.write(text)
    for p in (stem + ".json", stem + ".txt"):
        bench.give_to_user(p)
    say("")
    say(text)
    say(f"Saved: {stem}.json")
    say(f"       {stem}.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
