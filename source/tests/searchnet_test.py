#!/usr/bin/env python3
"""Web search when the AI's own reader can't reach the internet but this computer is online (bug found on v0.8.2).

  1  Plan B (news feeds, then a search page in Firefox) is skipped for a policy, and for network failures only when
     this computer is offline; online, a network failure still gets plan B.
  2  After a failed search, the AI is still told that read_web_page (Firefox) works when the user asks for it.
  3  The advice to the person says "online, but the reader couldn't reach the service" when the computer is online.

The sandbox's own network (netbox.py) is checked live by tests/ui082_test.py --phase sandbox.

    python3 tests/searchnet_test.py --src .
Licensed under the Apache License, Version 2.0.
"""
import argparse
import os
import sys
import types

ap = argparse.ArgumentParser()
ap.add_argument("--src", default="/opt/aios")
a = ap.parse_args()
sys.path.insert(0, os.path.join(a.src, "aiosd"))
import websearch  # noqa: E402

res = []


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" -- {detail}"))


task = types.SimpleNamespace()
net = [{"kind": "network", "name": "DuckDuckGo", "error": "[Errno -3] Temporary failure in name resolution"}]
check("Network failure while online: plan B still runs", websearch.planb_allowed(task, net, online=True))
check("Network failure while offline: no plan B (Firefox can't help either)", not websearch.planb_allowed(task, net, online=False))
check("A policy that leaves out every service: no plan B, online or not",
      not websearch.planb_allowed(task, [{"kind": "policy", "name": "x", "error": "y"}], online=True))
check("Another failure (blocked, key): plan B runs", websearch.planb_allowed(task, [{"kind": "blocked", "name": "x", "error": "y"}], online=False))
stopped = types.SimpleNamespace(_policy_stop="Work only")
check("A policy stop in the task: no plan B", not websearch.planb_allowed(stopped, net, online=True))

t = types.SimpleNamespace(_search_off="DuckDuckGo: name lookup failed", _search_fix="")
w = websearch._stopped_words(t)
check("After a failed search the AI is told not to search again, but that read_web_page (Firefox) still works",
      "Do not search again" in w and "read_web_page" in w and "Firefox" in w, w)

s = websearch.Search.__new__(websearch.Search)
saved = websearch._online
try:
    websearch._online = lambda: True
    on = s.fix_words(net, ["duckduckgo"])
    websearch._online = lambda: False
    off = s.fix_words(net, ["duckduckgo"])
finally:
    websearch._online = saved
check("Online: the advice doesn't tell the person to check their internet", "online" in on and "check it" not in on, on)
check("Offline: the advice says the internet is needed", "internet connection" in off, off)

print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
