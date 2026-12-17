#!/usr/bin/env python3
"""Svareon routing benchmark: sort the asks of the routing sets with a real model (or the word rules alone) and count
how many get the expected kind and first route.

Three sets (v0.8.2, A1 and bug RT-2), each ask with its expected kind (intent.py) and first route (routes.py):
  main       tests/fixtures/routing-set.json       the 35 asks (5 per kind); target 32 of 35 with the model
  reworded   tests/fixtures/routing-reworded.json  35 rewordings of the same asks, same order and kinds
  everyday   tests/fixtures/routing-everyday.json  46 everyday asks across every kind (calendar, reminders, maths too)

  routing_bench.py --url http://127.0.0.1:8081      # a running llama-server with the chat model (no internet needed)
  routing_bench.py --no-model                       # the word rules alone (the fallback when no model is ready)
  routing_bench.py --no-model --set everyday        # one set (a name above or a path to a JSON file)
  routing_bench.py --url ... --json out.json        # also save the scores as JSON (aios-scorecard uses this)
Prints one line per ask that was sorted wrong, a RESULT line per set and a TOTAL line; exits 1 when the main set is
below --target.
Licensed under the Apache License, Version 2.0.
"""
import argparse
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SETS = {"main": "routing-set.json", "reworded": "routing-reworded.json", "everyday": "routing-everyday.json"}

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="")
ap.add_argument("--no-model", action="store_true")
ap.add_argument("--target", type=int, default=32, help="right answers needed on the main set (default 32 of 35)")
ap.add_argument("--set", action="append", default=[], help="main, reworded, everyday or a JSON path (repeat; default all)")
ap.add_argument("--aiosd", default=os.path.join(HERE, "..", "aiosd"), help="the aiosd folder to test (default ../aiosd)")
ap.add_argument("--json", default="", help="also save the scores to this JSON file")
ap.add_argument("--quiet", action="store_true", help="no WRONG lines")
a = ap.parse_args()
sys.path.insert(0, a.aiosd)
import intent  # noqa: E402
import routes  # noqa: E402


def complete(messages, grammar=None, max_tokens=3):
    body = {"messages": messages, "stream": False, "temperature": 0.0, "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False}}
    if grammar:
        body["grammar"] = grammar
    req = urllib.request.Request(a.url.rstrip("/") + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["choices"][0]["message"].get("content") or ""


if not a.no_model and not a.url:
    ap.error("give --url of a running llama-server, or --no-model")
names = a.set or list(SETS)
how = "word rules only" if a.no_model else "model"
out = {"how": how, "sets": {}}
exit_code = 0
all_good = all_n = 0
for name in names:
    path = os.path.join(HERE, "fixtures", SETS[name]) if name in SETS else name
    label = name if name in SETS else os.path.splitext(os.path.basename(name))[0]
    asks = json.load(open(path))["asks"]
    good, t0, wrong, per_kind, fell_back = 0, time.time(), [], {}, 0
    for x in asks:
        if a.no_model:
            k = intent.guess_kind(x["ask"])
        else:
            k, by = intent.sort_ask_how(x["ask"], complete)
            fell_back += by == "words"       # the model's answer couldn't be read, so the word rules sorted it
        r = routes.first_route(k, x["ask"])
        right = k == x["kind"] and r == x["route"]
        pk = per_kind.setdefault(x["kind"], [0, 0])
        pk[1] += 1
        if right:
            good += 1
            pk[0] += 1
        else:
            wrong.append({"ask": x["ask"], "got": k, "route": r, "want": x["kind"], "want_route": x["route"]})
            if not a.quiet:
                print(f"WRONG [{label}] {x['ask']!r}: sorted as {k} (first route {r}), expected {x['kind']} ({x['route']})")
    secs = time.time() - t0
    tgt = a.target if label == "main" else None
    print(f"RESULT {label}: {good}/{len(asks)} sorted right ({how}; {secs:.1f} s"
          + (f"; target {tgt}" if tgt is not None else "")
          + (f"; {fell_back} sorted by the word rules because the model's answer couldn't be read" if fell_back else "")
          + ")", flush=True)
    out["sets"][label] = {"right": good, "total": len(asks), "secs": round(secs, 1), "per_kind": per_kind,
                          "wrong": wrong, "target": tgt, "fell_back": fell_back}
    all_good += good
    all_n += len(asks)
    if tgt is not None and good < tgt:
        exit_code = 1
print(f"TOTAL {all_good}/{all_n} sorted right over {len(out['sets'])} set{'s' if len(out['sets']) != 1 else ''} ({how})")
out["right"], out["total"] = all_good, all_n
if a.json:
    with open(a.json, "w") as f:
        json.dump(out, f, indent=1)
        f.write("\n")
sys.exit(exit_code)
