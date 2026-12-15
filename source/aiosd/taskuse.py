"""What a task used (v0.8): the Skills, Apps and Tools tabs of its window, and the "1 skill · 1 app · 5 tools" counts on
its desk card.

Read only. These records say what happened; nothing in them can change a setting, take back a grant or run anything.
They are kept in the task's own saved data (task.meta["use"]), written by the service from what it did, never from
model text: a tool's result is reduced to one of a few fixed outcomes, and only an error's first line is kept.

Licensed under the Apache License, Version 2.0. See LICENSE.
"""
import json
import re
import time
import urllib.parse

MAX_ROWS = 80
# Which tools open which app (Apps tab). Firefox rows also keep the site.
APP_OF = {"read_web_page": "Firefox", "web_page_act": "Firefox", "mail_search": "Thunderbird", "mail_read": "Thunderbird",
          "mail_draft": "Thunderbird", "open_in_editor": "Markdown editor", "take_screenshot": "Screenshot",
          "read_screen": "Screen reading"}
OUTCOME_WORDS = {"worked": "Worked", "failed": "Didn't work", "blocked": "Blocked: a protected place",
                 "policy": "Blocked by your policy", "no": "You said no", "stopped": "Stopped by you (Stop)"}


def _use(task):
    u = task.meta.get("use")
    if not isinstance(u, dict):
        u = {"skills": [], "apps": [], "tools": []}
        task.meta["use"] = u
    for k in ("skills", "apps", "tools"):
        if not isinstance(u.get(k), list):
            u[k] = []
    return u


def outcome(result):
    """One of worked | failed | blocked | policy | no | stopped, from a tool's answer to the model."""
    r = str(result or "").strip()
    low = r.lower()
    if low.startswith("stopped by you"):
        return "stopped"
    if low.startswith("blocked: that is a protected place") or (low.startswith("not done:") and "can only be changed by the user" in low):
        return "blocked"
    if "user's policy" in low and low.startswith("not done"):
        return "policy"
    if low.startswith("the user did not allow") or low.startswith("not done: the user said no"):
        return "no"
    if low.startswith("error") or low.startswith("failed") or low.startswith("couldn't") or low.startswith("could not"):
        return "failed"
    return "worked"


def skill_used(task, skill, prompt=""):
    """The skill picked for this task, and why: its keywords found in the ask (or the model's own pick)."""
    p = str(prompt or "").lower()
    hits = [kw for kw in (skill.get("keywords") or []) if kw and
            re.search(r"(?<![^\W_])" + re.escape(str(kw).lower()) + r"(?![^\W_])", p)]
    u = _use(task)
    if any(s.get("name") == skill.get("name") for s in u["skills"]):
        return
    u["skills"].append({"name": str(skill.get("name") or "")[:80], "source": "built in" if skill.get("source") == "OS" else "yours",
                        "words": hits[:6], "t": time.time()})
    del u["skills"][:-10]


def tool_done(task, call, result):
    """After each tool call: the tool, its outcome and, for apps, which app (and site)."""
    try:
        name = str(call["function"]["name"] or "")
        args = json.loads(call["function"].get("arguments") or "{}")
        args = args if isinstance(args, dict) else {}
    except (KeyError, TypeError, ValueError):
        return
    if not name:
        return
    oc = outcome(result)
    u = _use(task)
    detail = ""
    if oc == "failed":
        detail = str(result or "").strip().split("\n")[0][:120]
    u["tools"].append({"name": name[:60], "t": time.time(), "result": oc, "detail": detail})
    del u["tools"][:-MAX_ROWS]
    app, site = APP_OF.get(name), ""
    if name == "open_app":
        app = str(args.get("app") or "an app")[:40].strip().capitalize()
    if name in ("read_web_page",):
        try:
            site = (urllib.parse.urlsplit(str(args.get("url") or "")).hostname or "")[:80]
        except ValueError:
            site = ""
    if app:
        asked = bool(getattr(task, "_asked", False))
        u["apps"].append({"app": app, "site": site, "t": time.time(), "result": oc,
                          "ok": "you said no" if oc == "no" else "with your OK" if asked and oc != "blocked"
                          else "blocked" if oc in ("blocked", "policy") else "allowed without asking"})
        del u["apps"][:-MAX_ROWS]


def public(task):
    """{"skills": [...], "apps": [...], "tools": [{name, times, results: {outcome: n}, last, detail}], "counts": {...}}"""
    u = task.meta.get("use") if isinstance(task.meta.get("use"), dict) else {}
    tools, order = {}, []
    for r in u.get("tools") or []:
        n = r.get("name", "")
        if n not in tools:
            tools[n] = {"name": n, "times": 0, "results": {}, "first": r.get("t"), "last": r.get("t"), "detail": ""}
            order.append(n)
        x = tools[n]
        x["times"] += 1
        x["results"][r.get("result", "worked")] = x["results"].get(r.get("result", "worked"), 0) + 1
        x["last"] = r.get("t")
        if r.get("detail"):
            x["detail"] = r["detail"]
    trows = []
    for n in order:
        x = tools[n]
        x["words"] = ", ".join(f"{OUTCOME_WORDS.get(k, k)}" + (f" ×{v}" if v > 1 and len(x["results"]) > 1 else "")
                               for k, v in x["results"].items())
        trows.append(x)
    skills = list(u.get("skills") or [])
    apps = list(u.get("apps") or [])
    return {"skills": skills, "apps": apps, "tools": trows,
            "counts": {"skills": len(skills), "apps": len({a.get("app") for a in apps}), "tools": len(trows)}}
