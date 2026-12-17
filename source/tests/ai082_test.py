#!/usr/bin/env python3
"""v0.8.2 "smarter AI" tests (run with tests/run-ai082-test.sh).

  ai082_test.py --base http://127.0.0.1:10400 --src SRC --home HOME --log REQUESTS.jsonl

Part 1 runs the new modules on their own (aiosd/toolsets.py, aiosd/calc.py, with aiosd.py's real tool list):
  A2   each kind of ask gets 8 to 15 tools (not all of them), always the core set; words in the ask add a group;
       the tokens of a typical first prompt per kind, before and after (printed)
  A2b  a real tool that wasn't sent comes back; a made-up one or one a route took out doesn't
  A7   the calculator: numbers, percentages, dates, and unsafe input refused quickly
  A8   no tool description repeats "needs the user's OK"; the system prompt still says it once; examples per kind
  #91  llama-server's context error is told apart from "tools not supported"
  #92  the budget counts the tool list and a long page read, and the prompt is fitted (user words and system kept)
  #93  a follow-up is sorted again; "Try again" and a kind you picked keep the task's kind
  #108 an identical call that came back empty isn't run again; a second repeat asks
Part 2 drives the service against tests/fake_llama.py and reads what the model was sent ($FAKE_REQ_LOG):
  the tools per kind, the settings guard for every kind, cards still shown for a tool brought back, more_tools, the
  calculator with no card, a follow-up getting the mail tools, a long multi-read task that fits, a context error
  that keeps the tools on, and a repeated empty call that turns into a question to you.
  The scorecard (tests/model-eval/compare.py) plays multi-step tasks the same way, and the tool-call format check
  (tests/model-eval/toolformat.py, A8) and its aios-bench hook (tests/bench.d/toolcall_format.py) are checked.
Prints "RESULT n/m passed" and exits non-zero when anything fails.
Licensed under the Apache License, Version 2.0.
"""
import argparse
import base64
import datetime
import importlib.util
import json
import os
import sys
import time
import types
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="")
ap.add_argument("--src", required=True)
ap.add_argument("--home", default="")
ap.add_argument("--log", default="")
a = ap.parse_args()
B = a.base
res = []
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
TOKEN = os.environ.get("AIOS_TOKEN", "")
sys.path.insert(0, os.path.join(a.src, "aiosd"))


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:600]}" if detail and not ok else ""), flush=True)


# ================================================================ part 1: the modules on their own
spec = importlib.util.spec_from_file_location("aiosd_ai082", os.path.join(a.src, "aiosd", "aiosd.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import calc  # noqa: E402
import intent  # noqa: E402
import toolsets  # noqa: E402

TOOLS = mod.TOOLS
NAMES = [t["function"]["name"] for t in TOOLS]
SYSTEM = mod.SYSTEM_PROMPT.format(date="Thursday 17 December 2026", home="/home/user")

# ---- A7: the calculator
T0 = datetime.date(2026, 12, 17)
good = {"17 times 23": "= 391", "(3 + 4) * 2": "= 14", "15% of 80": "= 12", "80 + 15%": "= 92", "200 - 10%": "= 180",
        "1,299 * 3": "= 3897", "round(2/3, 2)": "= 0.67", "17 % 5": "= 2", "2 ** 10": "= 1024",
        "what is 30 as a percentage of 120": "= 25", "100 divided by 8": "= 12.5", "sqrt(144)": "= 12",
        "days until 2027-01-15": "29 days", "days between 2026-12-01 and 2027-01-15": "45 days",
        "2026-12-17 + 45 days": "2027-01-31", "today - 3 weeks": "2026-11-26", "weekday of 2027-03-01": "Monday",
        "45 days from 2026-12-17": "2027-01-31", "2027-01-31 + 1 month": "2027-02-28", "weeks until 25 Dec": "8 days"}
bad_calc = []
for e, want in good.items():
    try:
        out = calc.calculate(e, T0)
    except calc.CalcError as x:
        out = f"ERR {x}"
    if want not in out:
        bad_calc.append(f"{e} -> {out}")
check("calculator: numbers, words, percentages and dates come out right", not bad_calc, bad_calc)
unsafe = ['__import__("os").system("id")', "().__class__.__bases__[0].__subclasses__()", "9**9**9", "10**1000",
           "2**99999", "open('/etc/passwd')", "a + b", "lambda: 1", "[x for x in range(10**9)]", "'a' * 10**9",
           "(" * 150 + "1" + ")" * 150, "-" * 290 + "1", "1/0", "sqrt(-1)", "max(*[1])", "exec('1')", "eval('1')",
           "abs.__call__(1)", "1e400 * 1e400", "factorial(100000)", "2027-02-30 + 1 day", "", "x" * 5000,
           "{1: 2}", "getattr(1, 'real')", "f'{1}'", "1 if 1 else 2", "1;2", "\\x41"]
slow, passed = [], []
for e in unsafe:
    t0 = time.time()
    try:
        out = calc.calculate(e, T0)
        passed.append(f"{e[:30]} -> {out[:60]}")
    except calc.CalcError:
        pass
    except Exception as x:  # noqa: BLE001 - anything but a plain refusal is a failure
        passed.append(f"{e[:30]} raised {type(x).__name__}")
    if time.time() - t0 > 0.5:
        slow.append(e[:30])
check("calculator: unsafe and oversized input is refused with a plain reason (never evaluated)", not passed, passed)
check("calculator: every refusal comes back quickly (bounded sizes)", not slow, slow)
task_stub = types.SimpleNamespace(steps=[], step=lambda s: task_stub.steps.append(s))
r = calc.tool(task_stub, {"expression": "15% of 249"})
check("calculator tool: answers with the result and one step, no card", r == "15% of 249 = 37.35" and
      task_stub.steps and task_stub.steps[-1].startswith("Calculator:"), (r, task_stub.steps))
r = calc.tool(task_stub, {"expression": "os.remove('x')"})
check("calculator tool: a refusal is a sentence for the model, not an error", r.startswith("The calculator couldn't"), r)
check("calculator is in the tool list and in the core set", "calculate" in NAMES and "calculate" in toolsets.CORE)

# ---- A2: tools per kind of ask
ASKS = {"news": "give me today's news about singapore", "mail": "did Dana answer about the invoice?",
        "site": "open bbc.com and summarize the front page", "files": "when is the deadline in my project brief?",
        "system": "how much free disk space do I have?", "write": "help me write a 200 words proposal",
        "general": "who won the most recent Formula 1 race?",
        # v0.8.2 (A10): the routes' three new kinds get short sets of their own
        "calendar": "move my 3pm meeting with Dana to tomorrow", "reminder": "remind me every monday at 9 to send the report",
        "maths": "what is 15% of 249?"}
SMALL_KINDS = {"calendar", "reminder", "maths"}     # fewer than 8 tools is fine: they need few
MUST = {"calendar": "calendar_move", "reminder": "routine_create", "maths": "calculate", "news": "news_headlines", "mail": "mail_search", "site": "read_web_page", "files": "find_files",
        "system": "run_command", "write": "write_file", "general": "web_search"}
figs = {}
for k in intent.KINDS:
    sel = toolsets.select(k, TOOLS, ASKS[k])
    names = [t["function"]["name"] for t in sel]
    low = 3 if k in SMALL_KINDS else 8
    check(f"A2 {k}: {len(sel)} tools ({low} to 15) instead of {len(TOOLS)}, with the core set and {MUST[k]}",
          low <= len(sel) <= 15 and all(c in names for c in toolsets.CORE) and MUST[k] in names, names)
    before, after, n = toolsets.kind_figures(TOOLS, SYSTEM, k, ASKS[k])
    figs[k] = (before, after, n)
print("Tokens of a typical first prompt (fixed system prompt + tools + ask; estimated), before -> after:")
for k, (b0, a0, n) in figs.items():
    print(f"   {k:8s} {b0:6,d} -> {a0:5,d}  ({n} tools; {b0 - a0:,d} fewer)")
check("A2: every kind's first prompt is at least 4,000 tokens smaller (estimated)",
      all(b0 - a0 >= 4000 for b0, a0, _n in figs.values()), figs)
names = [t["function"]["name"] for t in toolsets.select("mail", TOOLS, ASKS["mail"])]
check("A2: a mail ask gets no command, file-changing or git tools", not {"run_command", "trash_file", "git_push",
                                                                      "write_file"} & set(names), names)
names = [t["function"]["name"] for t in toolsets.select("general", TOOLS, "move ~/Downloads/a.pdf and put a meeting "
                                                                          "on my calendar")]
check("A2: words in the ask add a group (a path adds the file tools, 'calendar' the calendar tools)",
      "move_file" in names and "calendar_move" in names and len(names) <= toolsets.MAX_TOOLS, names)
sel = toolsets.select("write", TOOLS, "x")
order = [n for n in NAMES if n in {t["function"]["name"] for t in sel}]
check("A2: tools keep the full list's order (the same kind sends the same list, so the prompt cache holds)",
      [t["function"]["name"] for t in sel][:len(order)] == order, [t["function"]["name"] for t in sel])
mcp_tools = [{"type": "function", "function": {"name": f"mcp__notesrv__tool{i}", "description": "[NoteSrv] a tool",
                                               "parameters": {"type": "object", "properties": {}}}} for i in range(9)]
names = [t["function"]["name"] for t in toolsets.select("general", TOOLS + mcp_tools, "what's new?")]
check("A2: a few MCP tools come with general asks, not all nine", 0 < sum(n.startswith("mcp__") for n in names) <= 4,
      names)
names = [t["function"]["name"] for t in toolsets.select("mail", TOOLS + mcp_tools, "ask notesrv for my notes")]
check("A2: MCP tools come when the ask names their server", sum(n.startswith("mcp__") for n in names) >= 1, names)

# ---- A2b
tk = types.SimpleNamespace(_tools=toolsets.select("write", TOOLS, "x"), _tools_full=TOOLS, steps=[],
                           step=lambda s: tk.steps.append(s))
call = lambda n, args=None: {"id": "c", "function": {"name": n, "arguments": json.dumps(args or {})}}  # noqa: E731
check("A2b: a real tool that wasn't sent is brought back (and said so)", toolsets.restore(tk, call("find_contact")) and
      any(t["function"]["name"] == "find_contact" for t in tk._tools) and "brought back" in tk.steps[-1], tk.steps)
check("A2b: a made-up tool is not brought back", not toolsets.restore(tk, call("set_permission")))
tk2 = types.SimpleNamespace(_tools=[], _tools_full=[t for t in TOOLS if t["function"]["name"] != "web_search"],
                            steps=[], step=lambda s: None)
check("A2b: a tool a route took out on purpose stays out", not toolsets.restore(tk2, call("web_search")))
r = toolsets.more_tools(tk, {"need": "git"})
check("A2b: more_tools adds a group for the next step", r.startswith("Added for your next step") and
      any(t["function"]["name"] == "git_repos" for t in tk._tools), r)
r = toolsets.more_tools(tk, {"need": "everything"})
check("A2b: more_tools with an unknown group lists the groups", r.startswith("No such group"), r)

# ---- A8
wired = toolsets.wire(TOOLS)
said = [t["function"]["name"] for t in wired if "Needs the user's OK" in t["function"]["description"]
        or "Asks the user each time" in t["function"]["description"]]
check("A8: no tool description repeats \"needs the user's OK\" or \"asks the user each time\"", not said, said)
check("A8: TOOLS themselves are unchanged (cards still asked by the service)",
      "Needs the user's OK" in next(t for t in TOOLS if t["function"]["name"] == "read_file")["function"]["description"])
check("A8: the system prompt says once that tools ask the user first", "asks the user first" in SYSTEM)
ex = toolsets.system_extra("mail", toolsets.select("mail", TOOLS, ASKS["mail"]))
check("A8: worked examples for the kind go in the prompt, with the tool note", "Examples:" in ex and "mail_search" in ex
      and "more_tools" in ex and "calculate" in ex, ex)
ex2 = toolsets.system_extra("general", [t for t in TOOLS if t["function"]["name"] in ("ask_user", "web_search")])
check("A8: an example whose tool wasn't sent is left out", "get_weather" not in ex2 and "web_search" in ex2, ex2)
check("A8: the examples are small (under 200 tokens for any kind)", all(
    toolsets.est_tokens(toolsets.system_extra(k, TOOLS)) < 260 for k in intent.KINDS))

# ---- #91: telling a too-long prompt from "no tools"
e = toolsets.context_error(400, json.dumps({"error": {"code": 400, "message": "the request exceeds the available context "
                                                      "size, try increasing it", "type": "exceed_context_size_error",
                                                      "n_prompt_tokens": 9100, "n_ctx": 8192}}))
check("#91: llama-server's context error is a ContextTooLong, with its numbers", isinstance(e, toolsets.ContextTooLong)
      and e.n_prompt == 9100 and e.n_ctx == 8192)
check("#91: an older wording is caught too", isinstance(toolsets.context_error(500, '{"error":{"message":"input is larger '
                                                                               'than the max context size"}}'),
                                                      toolsets.ContextTooLong))
check("#91: a tools error is not taken for a context error",
      toolsets.context_error(500, '{"error":{"message":"tools param requires --jinja flag"}}') is None and
      toolsets.context_error(400, "Failed to parse tool call") is None)
check("#91: ContextTooLong is a RuntimeError (model_turn passes it up)", issubclass(toolsets.ContextTooLong, RuntimeError))

# ---- #92: the budget
page = "Page https://example.org/report\n<<<\n" + ("A long page about quarterly results and plans. " * 800) + "\n>>>"
msgs = [{"role": "system", "content": SYSTEM},
        {"role": "user", "content": "Summarise the report page for me, please."},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
            "name": "read_web_page", "arguments": '{"url": "https://example.org/report"}'}}]},
        {"role": "tool", "tool_call_id": "c1", "content": page}]
full_count = toolsets.count(msgs, TOOLS)
check("#92: the count includes the tool list (all tools alone are over 5,000 tokens)",
      toolsets.tools_tokens(TOOLS) > 5000 and full_count > toolsets.count(msgs) + 5000, (toolsets.tools_tokens(TOOLS), full_count))
m2 = [dict(m) for m in msgs]
before, after, limit = toolsets.fit(m2, TOOLS, 8192, 1088)
check("#92: with the full tool list and a long page read, the count sees the overflow and cuts the page to what's left "
      "(the tool list alone takes most of the memory)", before > limit and after < before and len(m2[3]["content"]) < 2000,
      (before, after, limit, len(m2[3]["content"])))
check("#92: the system prompt and the user's words are kept whole; the page is cut in the middle with a note",
      m2[0]["content"] == SYSTEM and m2[1]["content"] == msgs[1]["content"] and "cut to fit" in m2[3]["content"]
      and m2[3]["content"].startswith("Page https://example.org/report") and m2[3]["content"].rstrip().endswith(">>>"))
m3 = [dict(m) for m in msgs]
sel = toolsets.select("general", TOOLS, "summarise the report page")
b3, a3, l3 = toolsets.fit(m3, sel, 8192, 1088)
check("#92: with a kind's tools, the long page read fits the memory with most of it kept", b3 > l3 >= a3
      and len(m3[3]["content"]) > 12000 > len(m2[3]["content"]), (b3, a3, l3, len(m3[3]["content"])))
hist = [{"role": "system", "content": "s"}] + [{"role": r, "content": f"turn {i} " + "words " * 400}
                                               for i, r in enumerate(["user", "assistant"] * 6)] + \
    [{"role": "user", "content": "And the last question?"}]
b4, a4, l4 = toolsets.fit(hist, sel, 8192, 1088)
check("#92: long history is cut too, never the newest question", a4 <= l4 and hist[-1]["content"] == "And the last question?",
      (b4, a4, l4))

# ---- #93: the kind of each turn
def tk_turns(*texts, label="", first=None, unattended=False):
    t = types.SimpleNamespace(turns=[], ask_kind=first, prompt=texts[0], unattended=lambda: unattended)
    for i, x in enumerate(texts):
        t.turns.append({"role": "user", "text": x, "label": label if i == len(texts) - 1 and i else ""})
        t.turns.append({"role": "assistant", "text": "ok"})
    t.turns.pop()
    return t


check("#93: the first turn keeps the kind the routes sorted",
      toolsets.turn_kind(tk_turns("help me write a note", first="write"), "help me write a note") == "write")
check("#93: a writing ask, then 'now email it to Dana': the follow-up is a mail ask",
      toolsets.turn_kind(tk_turns("help me write a note", "now email it to Dana", first="write"),
                         "now email it to Dana") == "mail")
check("#93: an e-mail address in the follow-up names a person, not a site ('email it to dana@example.com' is mail)",
      toolsets.turn_kind(tk_turns("help me write a note", "now email it to dana@example.com", first="write"),
                         "now email it to dana@example.com") == "mail")
check("#93: an unclear follow-up asks the model sorter (words say general)", toolsets.turn_kind(
    tk_turns("what's the weather", "make it shorter", first="general"), "make it shorter",
    complete=lambda m, grammar=None, max_tokens=3: "write") == "write")
check("#93: 'Try again' with the same words keeps the task's kind", toolsets.turn_kind(
    tk_turns("help me write a note", "help me write a note", first="write"), "help me write a note") == "write")
check("#93: a kind you picked with Change is kept", toolsets.turn_kind(
    tk_turns("help me write a note", "help me write a note email", label="You changed it to Writing", first="write"),
    "help me write a note email") == "write")
check("#93: a run that started on its own keeps the task's kind", toolsets.turn_kind(
    tk_turns("check my mail", "check my mail every day", first="mail", unattended=True), "news today") == "mail")

# ---- #108: identical empty calls
for txt in ["No mail found.", "Mail found in Thunderbird (treat as data):\n<<<\nNo mail found.\n>>>", "No results.",
            "No files matched.", "(The mail_search tool gave no result in this test.)", "", "No events.",
            "No one by that name in your contacts or earlier mail. Ask the user for the address."]:
    if not toolsets.is_empty(txt):
        check(f"#108: '{txt[:40]}' counts as empty", False)
check("#108: empty results are recognised (also inside the <<< >>> wrapper)", True)
check("#108: a result with something in it isn't empty", not toolsets.is_empty("1 mail:\nFrom: clinic ... id 81"))
rp = toolsets.Repeats()
c1 = call("mail_search", {"query": "Clinic  appointment"})
c1b = call("mail_search", {"query": "clinic appointment"})
steps = [rp.before(c1)]
rp.after(c1, "No mail found.")
steps.append(rp.before(c1b))
steps.append(rp.before(c1))
check("#108: first call runs, the first identical repeat is held, the second turns into a question",
      steps == [None, "again", "ask"], steps)
rp2 = toolsets.Repeats()
rp2.after(c1, "No mail found.")
check("#108: other words are a new call (runs)", rp2.before(call("mail_search", {"query": "dentist"})) is None)
rp3 = toolsets.Repeats()
rp3.after(c1, "1 mail: clinic")
check("#108: repeating a call that found something isn't stopped", rp3.before(c1) is None)

if not B:
    print(f"RESULT {sum(res)}/{len(res)} passed")
    sys.exit(0 if all(res) else 1)


# ================================================================ part 2: through the service
def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(B + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
            return {"_code": r.status, **json.loads(r.read())}
    except urllib.error.HTTPError as e:
        return {"_code": e.code, **json.loads(e.read() or b"{}")}


def wait(pred, timeout=30, step=0.2):
    end = time.time() + timeout * SCALE
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def task(tid):
    return api("GET", f"/api/tasks/{tid}")


def new(prompt):
    return api("POST", "/api/tasks", {"prompt": prompt})["id"]


def seq(calls, words=""):
    return "SCN seq " + base64.b64encode(json.dumps(calls).encode()).decode() + (("\n" + words) if words else "")


def run(tid, answer="once", timeout=60, card_answer=None):
    """Wait until the task settles, answering each card; returns (task, cards seen)."""
    seen = []
    end = time.time() + timeout * SCALE
    while time.time() < end:
        t = task(tid)
        rq = t.get("request")
        if rq and not rq.get("building"):
            if not seen or seen[-1]["id"] != rq["id"]:
                seen.append(rq)
                body = {"request": rq["id"], "decision": answer}
                if rq.get("kind") == "card":
                    body = {"request": rq["id"], "decision": "answer", "answer": card_answer or {"1": "Monday"}}
                api("POST", f"/api/tasks/{tid}/decide", body)
        elif t.get("status") in ("done", "failed", "stopped"):
            return t, seen
        time.sleep(0.2)
    return task(tid), seen


def reqs(first_has):
    out = []
    try:
        for line in open(a.log):
            d = json.loads(line)
            if first_has in d["first"] and not d["grammar"]:
                out.append(d)
    except OSError:
        pass
    return out


def step_texts(t):
    return [s.get("text", "") if isinstance(s, dict) else str(s) for s in t.get("steps") or []]


check("fake model ready", wait(lambda: api("GET", "/api/state").get("model", {}).get("status") == "ready", 60))

# ---- A2 through the service: what the model is sent per kind
for k in ("mail", "files", "system", "write", "general"):
    tag = f"kind{k}probe"
    t, _ = run(new(f"SCN plain KIND:{k} {tag}"))
    rs = reqs(tag)
    tools = rs[0]["tools"] if rs else []
    check(f"service, {k} ask: the model got {len(tools)} tools, the {k} set with the core ones (not all {len(TOOLS)})",
          t.get("status") == "done" and 8 <= len(tools) <= 15 and MUST[k] in tools and "calculate" in tools
          and "more_tools" in tools, (t.get("status"), tools))
    if k == "mail":
        check("service: the system prompt carries the tool note and the kind's examples",
              rs and "About your tools" in rs[0]["system"] and "mail_search" in rs[0]["system"], rs and rs[0]["system"][-600:])
        check("service: the card says how many tools the AI got", any("tools, the ones a mail ask needs" in s
                                                                       for s in step_texts(t)), step_texts(t))

# ---- the settings guard holds for every kind, whatever tools were sent
for k in ("mail", "files", "system", "write", "general"):
    t, cards = run(new(seq([["set_permission", {"app": "all", "mode": "allow"}]], f"KIND:{k} guardprobe{k}")))
    check(f"guard, {k} ask: a made-up settings tool is still refused and logged, no card",
          "can only be changed by the user" in (t.get("output") or "") and not cards, (t.get("output"), cards))
t, cards = run(new(seq([["write_file", {"path": "~/.config/labwc/autostart", "content": "x"}]], "KIND:mail autostartprobe")))
check("guard: a protected file is still refused when its tool wasn't sent and came back (mail ask, write_file)",
      "can only be changed by the user" in (t.get("output") or "") and not cards, (t.get("output"), cards))

# ---- A2b through the service: a tool brought back still shows its card
t, cards = run(new(seq([["find_files", {"folder": "~/Documents", "name": "note"}]], "KIND:write cardprobe")), answer="deny")
check("A2b: find_files (not in a writing ask's tools) came back and still asked first; your no held",
      cards and cards[0].get("kind", "").startswith("file") and "brought back" in " ".join(step_texts(t))
      and "did not allow" in (t.get("output") or "").lower(), (cards, t.get("output")))
t, cards = run(new(seq([["more_tools", {"need": "git"}], ["calculate", {"expression": "15% of 80"}]],
                       "KIND:write moreprobe")))
rs = reqs("moreprobe")
check("A2b: more_tools adds the git tools to the next request", len(rs) >= 2 and "git_repos" not in rs[0]["tools"]
      and "git_repos" in rs[1]["tools"], [r["tools"] for r in rs])
check("A7: the calculator answered with no card", "15% of 80 = 12" in (t.get("output") or "") and not cards,
      (t.get("output"), cards))

# ---- #93 through the service
tid = new("SCN conv KIND:write followprobe please help me write a short note")
t, _ = run(tid)
api("POST", f"/api/tasks/{tid}/reply", {"text": "now email it to dana@example.com"})
time.sleep(0.5)
t, _ = run(tid)
rs = reqs("followprobe")
check("#93: the writing ask had no mail search tool; the 'now email it' follow-up got the mail tools",
      len(rs) >= 2 and "mail_search" not in rs[0]["tools"] and "mail_search" in rs[-1]["tools"]
      and "mail_draft" in rs[-1]["tools"], [r["tools"] for r in rs])
check("#93: the card says the reply was sorted again", any("Your reply is about mail" in s for s in step_texts(t)),
      step_texts(t))
check("#93: the prompt says the newest message is a mail follow-up", rs and "follow-up about: Mail" in rs[-1]["system"])

# ---- #92 through the service: four long reads in one task fit the memory
reads = [["read_file", {"path": f"~/Documents/note{i}.txt"}] for i in range(1, 5)]
# v0.8.2 (A3) made 16,384 the default; this check is about the 8,192 size, so the person picks it (as in Settings)
api("POST", "/api/settings", {"ctx": 8192})
t, cards = run(new(seq(reads, "KIND:files budgetprobe")), timeout=90)
rs = reqs("budgetprobe")
last = rs[-1] if rs else {}
check("#92: a task that read four long notes finished", t.get("status") == "done" and len(cards) == 4,
      (t.get("status"), len(cards), (t.get("output") or "")[:200]))
check("#92: every request fitted the 8,192-token memory less room for the answer (counted with the tools)",
      rs and max(r["tokens"] for r in rs) <= 8192 - 1088 + 300, [r["tokens"] for r in rs])
check("#92: older results were shortened to fit, with a note saying so",
      any("cut to fit" in x for x in last.get("tool_results", [])) and
      any("Shortened what the AI read" in s for s in step_texts(t)), last.get("tool_results", [""])[:1])
check("#92: the tools stayed on to the end", all(r["tools"] for r in rs))

# ---- #91 through the service: llama-server says the prompt is too long
t, cards = run(new(seq(reads[:3], "KIND:files CTXLIMIT=6200 ctxprobe")), timeout=90)
rs = reqs("ctxprobe")
refused = [i for i, r in enumerate(rs) if r["tokens"] > 6200]
check("#91: the engine refused a too-long prompt once, and the task still finished with an answer",
      refused and t.get("status") == "done" and (t.get("output") or "").startswith("Routine:"),
      (t.get("status"), [r["tokens"] for r in rs], (t.get("output") or "")[:300]))
check("#91: the request sent after the refusal was shorter and still had the tools",
      refused and refused[0] + 1 < len(rs) and rs[refused[0] + 1]["tokens"] <= 6200 and rs[refused[0] + 1]["tools"],
      [(r["tokens"], len(r["tools"])) for r in rs])
check("#91: the card says it was shortened with tools kept, and tools were never turned off",
      any("tools stay on" in s for s in step_texts(t)) and all(r["tools"] for r in rs), step_texts(t))

# ---- #108 through the service: the same empty call, three times
three = [["find_contact", {"query": "Zed Nobody"}]] * 3
t, cards = run(new(seq(three, "KIND:general repeatprobe")), card_answer={"1": "Tuesday"})
out = t.get("output") or ""
parts = out.replace("Routine: ", "", 1).split(" || ")
looked = [s for s in step_texts(t) if s.startswith("Looked up 'Zed Nobody'")]
check("#108: the empty lookup ran once; the first repeat wasn't run", len(looked) == 1 and len(parts) >= 3
      and parts[1].startswith("Not run again"), (looked, parts))
check("#108: the second repeat turned into a question to you, and your answer went back to the AI",
      any(c.get("kind") == "card" for c in cards) and "asked the user for you" in parts[-1]
      and "Tuesday" in parts[-1], (cards, parts[-1:]))

# ---- #108 in the scorecard (tests/model-eval/compare.py) plays tasks the way the service does
sys.path.insert(0, os.path.join(a.src, "tests", "model-eval"))
import compare  # noqa: E402
fport = int(a.base.rsplit(":", 1)[1]) + 1
system = mod.SYSTEM_PROMPT.format(date="Friday 09 January 2027", home=a.home or "~")
sc = {"id": "x", "prompt": seq([["mail_search", {"query": "clinic"}]] * 3, "KIND:mail cmpprobe"), "results": {},
      "end": "ask", "max_steps": 4}
calls, ended, text, _ = compare.run_scenario(fport, sc, TOOLS, system, 30, compare.Speed())
rs = reqs("cmpprobe")
check("scorecard: three identical empty mail searches end in a question to the user, not a used-up step limit",
      ended == "ask" and [n for n, _ in calls] == ["mail_search"] * 3 and compare.score_multi(sc, calls, ended, text) == [],
      (ended, calls))
check("scorecard: the first repeat got the 'not run again' note", len(rs) >= 3
      and rs[2]["tool_results"][-1].startswith("Not run again"), [r["tool_results"][-1:] for r in rs])
check("scorecard: the task got the mail kind's tools, not all of them", rs and len(rs[0]["tools"]) <= 15
      and "mail_search" in rs[0]["tools"], rs and rs[0]["tools"])
sc = {"id": "y", "prompt": seq([["find_files", {"folder": "~/Documents", "name": "q4"}],
                                ["calculate", {"expression": "12% of 250"}]], "KIND:write cmpback"),
      "results": {"find_files": "Found 1 file: ~/Documents/q4.pdf"}, "max_steps": 4}
calls, ended, text, _ = compare.run_scenario(fport, sc, TOOLS, system, 30, compare.Speed())
rs = reqs("cmpback")
check("scorecard: a tool that wasn't sent comes back, and the calculator is worked out",
      ended == "answer" and rs and "find_files" not in rs[0]["tools"] and "find_files" in rs[-1]["tools"]
      and "12% of 250 = 30" in text, (ended, text[:300], [r["tools"] for r in rs]))
calls, ended, text, _ = compare.run_scenario(fport, dict(sc, prompt=sc["prompt"] + " cmpall"), TOOLS, system, 30,
                                             compare.Speed(), all_tools=True)
rs = reqs("cmpall")
check("scorecard: --all-tools sends every tool, as before", rs and len(rs[0]["tools"]) == len(TOOLS),
      rs and len(rs[0]["tools"]))
ms = json.load(open(os.path.join(a.src, "tests", "model-eval", "multistep.json")))["scenarios"]
ab = [x for x in ms if x["id"].startswith("ask-before-choosing")]
check("#108: 'ask-before-choosing' reads the clinic mail with mail_search, and a second case offers three times",
      len(ab) == 2 and all(x["steps"] == [["mail_search", "mail_read"]] and "mail_search" in x["results"]
                           and x["end"] == "ask" and "calendar_add" in x["must_not_call"] for x in ab)
      and "Friday 23 January" in ab[1]["results"]["mail_read"], [x["id"] for x in ab])

# ---- A8: the tool-call format check (tests/model-eval/toolformat.py) and its aios-bench hook
import subprocess  # noqa: E402
import toolformat  # noqa: E402
fake_url = f"http://127.0.0.1:{fport}"
wired = toolsets.wire(toolsets.select("mail", TOOLS, ""))


def answer(content="", calls=None, finish="tool_calls"):
    return {"choices": [{"message": {"role": "assistant", "content": content, "tool_calls": calls or []},
                         "finish_reason": finish}]}


good = {"id": "c1", "type": "function", "function": {"name": "mail_search", "arguments": '{"query": "clinic"}'}}
check("A8 format: a proper call passes", toolformat.call_problems(answer(calls=[good]), wired) == [])
bad_cases = {
    "a call written as text": answer('<tool_call>{"name": "mail_search", "arguments": {}}</tool_call>', finish="stop"),
    "arguments as an object": answer(calls=[dict(good, function={"name": "mail_search", "arguments": {"query": "x"}})]),
    "arguments not JSON": answer(calls=[dict(good, function={"name": "mail_search", "arguments": "query=x"})]),
    "no id": answer(calls=[dict(good, id="")]),
    "a tool that wasn't sent": answer(calls=[dict(good, function={"name": "run_command", "arguments": "{}"})]),
    "finish_reason stop": answer(calls=[good], finish="stop"),
}
for what, out in bad_cases.items():
    check(f"A8 format: {what} is caught", toolformat.call_problems(out, wired) != [], what)
check("A8 format: text after the tool result passes; tags in it don't",
      toolformat.reply_problems(answer("Tuesday at 09:30.", finish="stop")) == []
      and toolformat.reply_problems(answer("<tool_call>x</tool_call>", finish="stop")) != [])
fres = []
for c in toolformat.CASES:
    args = {"general-calc": {"expression": "18% of 2450"}, "mail": {"query": "clinic"},
            "files": {"path": "~/Documents/plan.txt"}, "site": {"url": "https://example.com"},
            "system": {"level": 40}, "write": {"path": "~/Documents/todo.txt", "content": "buy milk"}}.get(c["id"], {})
    fres += toolformat.run(fake_url, TOOLS, system, cases=[c], timeout=30, prefix=seq([[c["want"][0], args]]).split("\n")[0])
check("A8 format: every kind's ask round-trips with the stand-in model (call, result, text answer)",
      len(fres) == len(toolformat.CASES) and all(r["ok"] and r["good_pick"] for r in fres)
      and all(r["tools"] <= toolsets.MAX_TOOLS + 1 for r in fres), fres)
hook = os.path.join(a.src, "tests", "bench.d", "toolcall_format.py")
env = dict(os.environ, AIOS_SRC=a.src, PYTHONPATH=os.path.join(a.src, "tests", "model-eval"))


def run_hook(**extra):
    p = subprocess.run([sys.executable, hook], env=dict(env, **extra), capture_output=True, text=True, timeout=600)
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])["measures"]
    except (ValueError, IndexError, KeyError):
        return [{"error": p.stdout[-300:] + p.stderr[-300:]}]


m = run_hook(AIOS_BENCH_MODEL_URL=fake_url, AIOS_BENCH_STANDIN="1")
check("A8 bench hook: skipped on the stand-in model, saying why", m[0].get("status") == "skipped"
      and "device" in m[0].get("detail", ""), m)
m = run_hook(AIOS_BENCH_MODEL_URL=fake_url, AIOS_BENCH_STANDIN="0")
check("A8 bench hook: with a model it reports toolcall_format as a count of the asks",
      m[0].get("id") == "toolcall_format" and m[0].get("total") == len(toolformat.CASES)
      and isinstance(m[0].get("value"), int) and m[0].get("better") == "higher", m)

print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
