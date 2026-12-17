#!/usr/bin/env python3
"""Svareon v0.8 routing benchmark (route worker): sort the 35 asks (30 in v0.8, 5 Writing asks added in v0.8.1) of tests/fixtures/routing-set.json with a real model
and count how many get the expected kind (and so the expected first route). Target: 32 of 35 (9 in 10).

  routing_bench.py --url http://127.0.0.1:8081      # a running llama-server with the chat model (no internet needed)
  routing_bench.py --no-model                       # the word rules alone (the fallback when no model is ready)
Prints one line per ask that was sorted wrong and a RESULT line; exits 1 below --target.
Licensed under the Apache License, Version 2.0.
"""
import argparse
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "aiosd"))
import intent  # noqa: E402
import routes  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="")
ap.add_argument("--no-model", action="store_true")
ap.add_argument("--target", type=int, default=32)
ap.add_argument("--set", default=os.path.join(HERE, "fixtures", "routing-set.json"))
a = ap.parse_args()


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
asks = json.load(open(a.set))["asks"]
good, t0 = 0, time.time()
for x in asks:
    k = intent.guess_kind(x["ask"]) if a.no_model else intent.sort_ask(x["ask"], complete)
    r = routes.first_route(k, x["ask"])
    if k == x["kind"] and r == x["route"]:
        good += 1
    else:
        print(f"WRONG {x['ask']!r}: sorted as {k} (first route {r}), expected {x['kind']} ({x['route']})")
print(f"RESULT {good}/{len(asks)} sorted right ({'word rules only' if a.no_model else 'model'}; "
      f"{time.time() - t0:.1f} s; target {a.target})")
sys.exit(0 if good >= a.target else 1)
