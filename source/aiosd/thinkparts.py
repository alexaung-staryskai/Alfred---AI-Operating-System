"""v0.8 smarter AI, the "think" parts, joined to the service with small hooks in aiosd.py:

  1. Understood as: every ask is sorted into one kind (intent.py) before the AI acts. Task cards show the fixed line
     for the kind, with Change: picking another kind restarts the task from that kind, and the card says you changed
     it. The kind lives on the task as `task.ask_kind` (shared with routes.py), and in task.meta["think"] across
     restarts.
  5. Plan before acting (plans.py): multi-step asks get a short plan in a locked shape before the first step; simple
     asks skip it with no model call. Plans of tasks that went well are saved and reused as hints.
  6. The right-now note (rightnow.py), after the fixed part of the prompt.
  BR-2: the home place (homeplace.py) for weather and briefings.
  BR-3: the grouped task list (taskgroups.py) and the desk's "Close all" for tasks that didn't finish.
  Links in plain words: "Uses: Mail summary · its latest result".

Every setting here is human-only: the AI has no tool for any of it, the guard refuses made-up tools and outside
text that would change it (protect.py, guard.py), and only the desk's key reaches these routes.

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import re
import threading
import time
import traceback

import guard
import homeplace
import intent
import plans
import rightnow

_ctx = {"data_dir": None, "complete": None}
_bench_lock = threading.Lock()
BENCH_KEEP = 200

# Asks where the home place matters (weather and briefings).
_PLACE_RX = re.compile(r"(?i)\b(weather|forecast|rain|raining|snow|temperature|umbrella|sunny|wind|humid|"
                       r"brief(ing)?|morning\s+brief|good\s+morning|my\s+day|today)\b")
# Tool results that mean a step was refused, blocked or declined.
_REFUSED_RX = re.compile(r"^(Not done|Blocked|Stopped)\b|The user (did not|didn't|declined|closed|kept)|"
                         r"\bsaid no\b|not allowed", re.I)


def init(svc, data_dir, complete):
    """Called once when the service starts."""
    _ctx["data_dir"], _ctx["complete"] = data_dir, complete
    svc.plans = plans.PlanStore(os.path.join(data_dir(), "plans.json"))


def _now():
    return time.time()


def _t(task):
    th = task.meta.get("think")
    if not isinstance(th, dict):
        th = task.meta["think"] = {}
    return th


def settings(svc):
    st = svc.store.setting
    return {"plan_first": bool(st("plan_first", True)), "rightnow_titles": bool(st("rightnow_titles", True)),
            "home_place": st("home_place", None)}


def _user_text(task):
    for x in reversed(task.turns or []):
        if x.get("role") == "user":
            return x.get("text") or ""
    return task.prompt or ""


def _turn_start(task):
    for x in reversed(task.turns or []):
        if x.get("role") == "user":
            return x.get("t") or task.created
    return task.created


# ---------------------------------------------------------------- 1. understood as
def ensure_kind(agent, task):
    """The ask's kind: kept if already set (by you, by routes.py or an earlier turn), else sorted once."""
    th = _t(task)
    k = getattr(task, "ask_kind", None)
    if k not in intent.KINDS:
        k = th.get("kind") if th.get("kind") in intent.KINDS else None
    if k is None:
        svc = agent.svc
        local = not task.cloud and svc.runtime.status == "ready"
        try:
            k, by = intent.sort_ask_how(_user_text(task), _ctx["complete"] if local else None)
        except Exception:  # noqa: BLE001
            k, by = intent.guess_kind(_user_text(task)), "words"
        th["kind_by"] = by
    task.ask_kind = k
    th["kind"] = k
    return k


def change_kind(svc, task, kind):
    """The desk's Change: restart the task from the kind you picked. No task waits for this."""
    if kind not in intent.KINDS:
        raise ValueError("kind must be one of " + ", ".join(intent.KINDS))
    if task.kind != "ask":
        raise ValueError("Only requests have a kind.")
    th = _t(task)
    old = th.get("kind") or getattr(task, "ask_kind", None) or ""
    th.update(kind=kind, kind_by="you", changed_from=old, changed_at=_now())
    th.pop("plan", None)
    task.ask_kind = kind
    text = _user_text(task)
    label = f"You changed it to {intent.LABEL[kind]}"
    svc.actions.add(task, "task.kind", f"Changed what the ask is about to {intent.LABEL[kind]}: {task.title}"[:300],
                    f"from {intent.LABEL.get(old, old or 'not sorted yet')}", how="you")
    busy = task.status in ("queued", "thinking", "running", "needs_you")

    def restart():
        if busy:
            task.stop("Stopped: you changed what this ask is about. Starting again.")
            t0 = _now()
            # Wait for the old run to let go of its slot, so two runs never share the task.
            while _now() - t0 < 30 and (svc.task_gate.holds(task) or svc.model_gate.holds(task)):
                time.sleep(0.1)
        try:
            svc.continue_task(task, text, label)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    if busy:
        threading.Thread(target=restart, daemon=True).start()
    else:
        restart()
    return {"ok": True, "kind": kind, "line": intent.understood_line(kind), "restarted": True}


# ---------------------------------------------------------------- the prompt part (after the fixed part)
def prompt_extra(agent, task):
    """Lines that go after the fixed part of the system prompt (so its cache is kept): the right-now note, the home
    place when it matters, the kind you chose, and the plan. Written by the service, never by the model."""
    if task.kind != "ask":
        return ""
    task._first_out = None
    task._think_refused = False
    th = _t(task)
    th["turn_t"] = _turn_start(task)
    th.pop("first_action_s", None)
    out = []
    try:
        kind = ensure_kind(agent, task)
        out.append(_rightnow_part(agent, task))
        svc = agent.svc
        text = _user_text(task)
        if _PLACE_RX.search(text) or task.schedule or task.trigger:
            out.append(homeplace.prompt_line(svc.store.setting("home_place", None)))
        if th.get("kind_by") == "you":
            out.append(f"The user said this ask is about: {intent.LABEL[kind]} ({intent.WHERE[kind].lower()}). "
                       "Work that way.")
        pl = maybe_plan(agent, task, kind)
        if pl:
            out.append(pl)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    agent.svc.save_conv(task)
    return "".join("\n\n" + x for x in out if x)


def _rightnow_part(agent, task):
    svc = agent.svc
    titles = bool(svc.store.setting("rightnow_titles", True))
    n = rightnow.note(titles=titles)
    _t(task)["rightnow"] = {"text": n["text"], "left_out": n["left_out"], "tokens_est": n["tokens_est"],
                            "titles": titles, "t": _now()}
    flagged = [x for x in n["left_out"] if x["why"] == "flagged"]
    if flagged:
        apps = ", ".join(sorted({x["app"] for x in flagged}))
        task.step(f"⚠ A window title read like an instruction, so the right-now note gives only the app's name ({apps})")
        svc.actions.add(task, "guard.note", f"Window title left out of the right-now note ({apps})",
                        "The title read like an instruction to the AI, so only the app's name was used.",
                        how="injection guard")
    return rightnow.prompt_part(n)


# ---------------------------------------------------------------- 5. plan before acting
def maybe_plan(agent, task, kind):
    svc = agent.svc
    th = _t(task)
    th.pop("plan", None)
    text = _user_text(task)
    if not svc.store.setting("plan_first", True):
        th["planned"] = "off"
        return ""
    if task.meta.get("reminder") or not plans.needs_plan(text, kind):
        th["planned"] = "simple"        # simple asks skip planning: no model call
        return ""
    t0 = _now()
    saved = svc.plans.match(text, kind)
    if saved and not guard.scan(" ".join(s["text"] for s in saved.get("steps", []))):
        card = plans.card(saved["steps"], "saved", saved.get("title", ""), saved.get("created"))
        card["saved_id"] = saved["id"]
        svc.plans.used(saved["id"])
        th.update(plan=card, planned="saved", plan_s=round(_now() - t0, 3))
        task.step(f"Started from a saved plan ({len(card['steps'])} steps)")
        return plans.prompt_lines(card)
    kinds = plans.kinds_for([t["function"]["name"] for t in (task._tools or [])])
    try:
        out, _calls = agent.stream(task, plans.prompt_messages(text, kinds), False,
                                   grammar=None if task.cloud else plans.grammar(kinds),
                                   max_tokens=plans.MAX_TOKENS, sink=lambda _s: None)
    except Exception as e:  # noqa: BLE001
        th["planned"] = "failed"
        task.step(f"Went ahead without a plan ({str(e)[:80]})")
        return ""
    steps, why = plans.parse(out, kinds)
    if steps and guard.scan(" ".join(s["text"] for s in steps)):
        steps, why = None, "words that read like an instruction"
    th["plan_s"] = round(_now() - t0, 3)
    if not steps:
        th["planned"] = "rejected"
        task.step(f"Left the plan out: it had {why}")
        svc.actions.add(task, "think.plan_rejected", f"Plan left out: it had {why}"[:300], (out or "")[:600],
                        how="format check")
        return ""
    card = plans.card(steps, "new")
    th.update(plan=card, planned="new")
    task.step(f"Planned {len(steps)} step{'s' if len(steps) != 1 else ''} before acting")
    return plans.prompt_lines(card)


def after_model(task, calls, text):
    """After each model turn: the plan step the first tool call belongs to shows as in hand (so a step waiting on
    its card isn't shown as not started), and the time to the first action (a tool call, or the first word)."""
    th = task.meta.get("think") if isinstance(task.meta.get("think"), dict) else None
    if th is None:
        return
    if calls and th.get("plan"):
        try:
            plans.tick(th["plan"], calls[0]["function"]["name"])
        except (KeyError, TypeError, IndexError):
            pass
    if th.get("first_action_s") is not None:
        return
    at = _now() if calls else getattr(task, "_first_out", None)
    if at is None and (text or "").strip():
        at = _now()
    if at is not None:
        th["first_action_s"] = round(max(0.0, at - (th.get("turn_t") or task.created)), 3)


def on_tool(agent, task, name, result):
    """After each tool: tick the plan; note a refused, blocked or declined step (such a task's plan is not saved)."""
    th = task.meta.get("think") if isinstance(task.meta.get("think"), dict) else None
    if th is None:
        return
    th["tools"] = int(th.get("tools") or 0) + 1
    if _REFUSED_RX.search(str(result or "")[:300]):
        task._think_refused = True
    pl = th.get("plan")
    if pl:
        plans.tick(pl, name)


def route_note(task, words):
    """routes.py may name the route a step took (plan B) in its own words."""
    pl = (task.meta.get("think") or {}).get("plan")
    if not pl:
        return
    cur = next((s for s in pl["steps"] if s["state"] == "doing"), None) or \
        next((s for s in pl["steps"] if s["state"] == "todo"), None)
    if cur is not None:
        cur["route"] = str(words)[:40]


def _answered(task):
    v = getattr(task, "answered_ok", None)
    if v is None:
        v = getattr(task, "_answered_ok", None)
    if v is None:
        return bool((task.display()[0] or "").strip())
    return bool(v)


def may_save(task, status):
    """Only plans of tasks that went well are kept: started by you (or your routine), finished, nothing refused,
    blocked or declined, and the answered check passed."""
    th = task.meta.get("think") or {}
    pl = th.get("plan")
    return bool(pl and pl.get("source") == "new" and status == "done" and task.status == "done"
                and not getattr(task, "_think_refused", False) and not task._policy_stop
                and not getattr(task, "_outcome", None) and not getattr(task, "_blocked_why", "")
                and not task.meta.get("made_by") and not (task.run_label or "").startswith("Rerun:")
                and int(th.get("tools") or 0) > 0 and _answered(task))


def on_finish(agent, task, status):
    if task.kind != "ask":
        return
    th = task.meta.get("think") if isinstance(task.meta.get("think"), dict) else None
    if th is None:
        return
    try:
        pl = th.get("plan")
        if pl:
            plans.finish(pl, status == "done" and task.status == "done")
        if may_save(task, status):
            p = agent.svc.plans.add(task.title, th.get("kind") or "general", pl["steps"], task.id)
            pl["saved_as"] = p["id"] if p else ""
            task.step("Saved this plan for next time (Settings > Storage > Memory > Saved plans)")
        _bench_add({"t": _now(), "task": task.id, "planned": th.get("planned", ""),
                    "first_action_s": th.get("first_action_s"), "plan_s": th.get("plan_s"),
                    "rightnow_tokens": (th.get("rightnow") or {}).get("tokens_est"), "status": task.status})
    except Exception:  # noqa: BLE001
        traceback.print_exc()


# ---------------------------------------------------------------- benchmark
def _bench_path():
    return os.path.join(_ctx["data_dir"](), "think-bench.json")


def _bench_read():
    try:
        with open(_bench_path()) as f:
            d = json.load(f)
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _bench_add(row):
    with _bench_lock:
        rows = (_bench_read() + [row])[-BENCH_KEEP:]
        tmp = _bench_path() + ".tmp"
        with open(tmp, "w") as f:
            json.dump(rows, f)
        os.replace(tmp, _bench_path())


def bench():
    """Time to first action (Enter to the first tool call or answer word), planning on and off."""
    rows = _bench_read()

    def avg(sel):
        xs = [r["first_action_s"] for r in rows if sel(r) and isinstance(r.get("first_action_s"), (int, float))]
        return {"n": len(xs), "avg_s": round(sum(xs) / len(xs), 3) if xs else None}
    toks = [r["rightnow_tokens"] for r in rows if isinstance(r.get("rightnow_tokens"), (int, float))]
    return {"rows": rows[-50:],
            "planned": avg(lambda r: r.get("planned") in ("new", "saved")),
            "planned_new": avg(lambda r: r.get("planned") == "new"),
            "planned_saved": avg(lambda r: r.get("planned") == "saved"),
            "planning_off": avg(lambda r: r.get("planned") == "off"),
            "simple": avg(lambda r: r.get("planned") == "simple"),
            "rightnow_tokens_avg": round(sum(toks) / len(toks), 1) if toks else None}


# ---------------------------------------------------------------- what the desk shows
def public(task):
    th = task.meta.get("think") if isinstance(task.meta.get("think"), dict) else {}
    k = th.get("kind") or getattr(task, "ask_kind", None)
    out = {"kind": k or "", "kind_label": intent.LABEL.get(k, "") if k else "",
           "understood": intent.understood_line(k) if k in intent.KINDS else "",
           "kind_by": th.get("kind_by", ""), "changed_from": th.get("changed_from", ""),
           "plan": th.get("plan"), "planned": th.get("planned", ""),
           "rightnow": th.get("rightnow"), "first_action_s": th.get("first_action_s")}
    try:
        out["uses_words"], out["used_by_words"] = link_words(task)
    except Exception:  # noqa: BLE001
        out["uses_words"], out["used_by_words"] = [], []
    return out


KINDS_PUBLIC = [{"kind": k, "label": intent.LABEL[k], "where": intent.WHERE[k],
                 "line": intent.understood_line(k)} for k in intent.KINDS]


# ---------------------------------------------------------------- links in plain words
def link_words(task):
    """"Uses: Mail summary · its latest result" and "Used by: Morning brief", for the task card."""
    tasks = task.svc.tasks
    uses = []
    for u in task.uses or []:
        o = tasks.get(u.get("id"))
        if o is None:
            continue
        how = "runs again when it changes" if u.get("reruns") else "its latest result"
        uses.append({"id": o.id, "title": o.title, "how": how,
                     "line": f"Uses: {o.title} · {how}", "ready": bool(o.last_result)})
    used_by = []
    for o in list(tasks.values()):
        if o.id == task.id or o.closed:
            continue
        for u in o.uses or []:
            if u.get("id") == task.id:
                used_by.append({"id": o.id, "title": o.title,
                                "how": "runs again when this changes" if u.get("reruns") else "uses its latest result",
                                "line": f"Used by: {o.title}"})
    return uses, used_by


# ---------------------------------------------------------------- BR-3: close the tasks that didn't finish
def close_unfinished(svc):
    import taskgroups
    done = []
    for t in taskgroups.closable(list(svc.tasks.values())):
        svc.close_task(t, how="you", logged="Closed (Close all, Didn't finish)", note="closed by you with Close all")
        done.append(t.id)
    return {"ok": True, "closed": len(done), "ids": done}


# ---------------------------------------------------------------- routes (only the desk's key reaches these)
def handle(svc, method, p, body, one=lambda k, d=None: d):
    """(code, json) or None when the path isn't one of ours."""
    if p == "/api/think/kinds" and method == "GET":
        return 200, {"kinds": KINDS_PUBLIC}
    if p == "/api/think/kind" and method == "POST":
        b = body()
        t = svc.tasks.get(str(b.get("task") or ""))
        if t is None:
            return 404, {"error": "No such task."}
        try:
            return 200, change_kind(svc, t, str(b.get("kind") or ""))
        except ValueError as e:
            return 400, {"error": str(e)}
    if p == "/api/think/plans" and method == "GET":
        return 200, {"plans": svc.plans.public(), "plan_first": bool(svc.store.setting("plan_first", True))}
    if p == "/api/think/plans/delete" and method == "POST":
        b = body()
        if b.get("all"):
            n = svc.plans.delete(None)
            svc.actions.add(None, "think.plans", f"Deleted all saved plans ({n})", how="you (Settings)")
        else:
            n = svc.plans.delete(str(b.get("id") or ""))
            svc.actions.add(None, "think.plans", "Deleted a saved plan", how="you (Settings)")
        return 200, {"ok": True, "deleted": n, "plans": svc.plans.public()}
    if p == "/api/think/rightnow" and method == "GET":
        titles = bool(svc.store.setting("rightnow_titles", True))
        n = rightnow.note(titles=titles)
        return 200, {**n, "titles": titles, "prompt": rightnow.prompt_part(n)}
    if p == "/api/think/bench" and method == "GET":
        return 200, bench()
    if p == "/api/think/close_unfinished" and method == "POST":
        return 200, close_unfinished(svc)
    if p == "/api/you/place" and method == "GET":
        return 200, {"place": svc.store.setting("home_place", None), "suggest": homeplace.suggest(),
                     "countries": homeplace.countries()}
    if p == "/api/you/places" and method == "GET":
        return 200, {"places": homeplace.places(str(one("q", "") or "")[:60])}
    if p == "/api/you/place" and method == "POST":
        b = body()
        try:
            v = homeplace.clean(b.get("place"))
        except ValueError as e:
            return 400, {"error": str(e)}
        svc.store.set_setting("home_place", v)
        svc.actions.add(None, "settings.change", ("Set your home place to " + homeplace.words(v)) if v
                        else "Cleared your home place", how="you (Settings)")
        return 200, {"ok": True, "place": v}
    return None

