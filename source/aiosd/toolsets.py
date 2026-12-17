"""v0.8.2 smarter AI: the right tools for each ask, a context budget that counts everything, and fewer wasted steps.

Joined to the service with small hooks in aiosd.py (Agent.chat, Agent.tool, Agent.stream_local, Agent.wire_tools,
Agent.history_messages). Every tool still goes through the same checks as before: the guard, your policies, the
protected places and the "needs your OK" cards all live in Agent.tool and the broker, not in the tool list, so
leaving a tool out of the list never skips a card or a check.

  A2   Send only the tools each kind of ask needs. Every ask is sorted into one kind (intent.py). Each kind has a
       short tool set (KIND_TOOLS); words in the ask add a group (a path adds the file tools, "calendar" the
       calendar tools, ...), and a small core set is always there (ask_user, calculate, more_tools). About 8 to 15
       tools instead of all 54: about 4,000 to 5,000 fewer tokens in an 8,192-token memory. The cloud keeps the full
       list (its memory is large).
  A2b  A needed tool that wasn't sent comes back: the model can call more_tools("mail") to get a group for its next
       step, and a call to a real tool that wasn't in the list is brought back and runs through the usual checks
       (a made-up tool is still refused). A tool a route took out on purpose (a named site wins over web search)
       stays out.
  #93  Each turn of a follow-up is sorted again: "now email it" after a writing ask gets the mail tools. Tools the
       task already used come along.
  #92  The budget counts what is really sent: the system prompt, the tool list, the history, the ask with what it
       read, and every tool result. Before each model call the prompt is fitted to the memory: older tool results
       are shortened first (head and tail kept), then the newest, then long text in the ask, then old turns.
  #91  A too-long prompt (llama-server's context error) is told apart from "the model can't use tools": the prompt
       is shortened and sent again with the tools kept. Before this, tools were turned off for the task.
  A7   The calculate tool (calc.py): maths and dates, no card.
  A8   "Needs the user's OK" is said once in the system prompt, not in every tool description; a few short worked
       examples for the kind of ask go in the prompt (counted in the budget).
  #108 The AI repeated an identical tool call that came back empty. The first repeat isn't run again: the model is
       told it already came back empty, to try other words or another tool, or to ask. A second repeat is turned
       into a question to the person (or, in a run nobody watches, an answer saying what was looked for).

Licensed under the Apache License, Version 2.0.
"""
import json
import math
import re

import calc
import intent

# ---------------------------------------------------------------- the tool sets
CORE = ("ask_user", "calculate", "more_tools")
MAX_TOOLS = 18          # the kind's set plus what the ask's words add, at most

GROUPS = {
    "files": ("find_files", "read_file", "list_folder", "write_file", "edit_file", "move_file", "rename_file",
              "trash_file", "make_folder", "open_in_editor"),
    "web": ("web_search", "read_web_page", "web_page_act"),
    "news": ("news_headlines",),
    "weather": ("get_weather",),
    "calendar": ("calendar_list", "calendar_add", "calendar_move", "respond_invite"),
    "mail": ("mail_search", "mail_read", "mail_draft", "find_contact"),
    "google": ("connector_read", "google_edit"),
    "commands": ("run_command",),
    "computer": ("open_app", "set_volume", "set_brightness", "wifi_control", "change_display", "clipboard_read",
                 "clipboard_write", "take_screenshot"),
    "screen": ("read_screen", "describe_image", "take_screenshot"),
    "routines": ("routine_list", "routine_create", "routine_change"),
    "git": ("git_repos", "git_read", "git_clone", "git_push_branch", "git_open_pr", "git_comment", "git_run_workflow",
            "git_commit", "git_push"),
    "tasks": ("my_tasks", "remember", "create_skill"),
    "apis": ("call_api",),          # and every MCP tool the user added (mcp__...)
}
GROUP_WORDS = {"files": "files and folders", "web": "web search and web pages", "news": "your news feeds",
               "weather": "the weather", "calendar": "the calendar", "mail": "mail in Thunderbird and contacts",
               "google": "connected Google, Microsoft and Zoom accounts", "commands": "commands in the sandbox",
               "computer": "apps, volume, brightness, Wi-Fi, display, clipboard", "screen": "the screen and pictures",
               "routines": "routines", "git": "git and code", "tasks": "your tasks, memory notes and skills",
               "apis": "APIs and tools the user added"}

KIND_TOOLS = {
    "news": ("news_headlines", "web_search", "read_web_page", "get_weather", "calendar_list", "my_tasks"),
    "mail": ("mail_search", "mail_read", "mail_draft", "find_contact", "calendar_list", "calendar_add",
             "connector_read", "find_files", "read_file"),
    "site": ("read_web_page", "web_page_act", "web_search", "write_file", "clipboard_write"),
    "files": GROUPS["files"] + ("describe_image",),
    "system": ("run_command", "open_app", "set_volume", "set_brightness", "wifi_control", "change_display",
               "clipboard_read", "clipboard_write", "take_screenshot", "read_screen", "read_file"),
    "write": ("write_file", "edit_file", "open_in_editor", "read_file", "mail_draft", "clipboard_write", "remember",
              "web_search"),
    # v0.8.2 (A10): the three new kinds routes.py sorts asks into
    "calendar": ("calendar_list", "calendar_add", "calendar_move", "respond_invite", "connector_read", "find_contact"),
    "reminder": ("routine_create", "routine_list", "routine_change"),
    "maths": ("calculate",),
    "general": ("web_search", "read_web_page", "get_weather", "news_headlines", "calendar_list", "calendar_add",
                "connector_read", "routine_list", "routine_create", "my_tasks", "remember", "find_contact"),
}

# Words in the ask that add a group, whatever its kind ("what's on my calendar" sorted as general still gets
# calendar_move if it says "move"). Plain word lists, no model.
_PATH = r"(?:~/|/home/|/tmp/|/mnt/|/media/)\S+|\b\S+\.(?:pdf|docx?|xlsx?|pptx?|txt|csv|md|odt|ods|json|log|py|sh)\b"
HINTS = [
    ("files", re.compile(rf"(?i){_PATH}|\b(files?|folders?|documents?|downloads|desktop|pdfs?|spreadsheets?)\b")),
    ("calendar", re.compile(r"(?i)\b(calendar|meeting|appointment|invite|invitation|event|agenda|schedule[ds]?|"
                            r"free\s+(?:on|at)|book\s+(?:a|the)\s+(?:slot|time))\b")),
    ("mail", re.compile(r"(?i)\b(e-?mails?|mails?|inbox|reply|thunderbird|draft\s+(?:a\s+)?(?:mail|message|reply))\b")),
    ("weather", re.compile(r"(?i)\b(weather|forecast|rain(?:ing|y)?|temperature|umbrella|humid(?:ity)?)\b")),
    ("routines", re.compile(r"(?i)\b(routines?|remind\s+me|every\s+(?:day|morning|evening|week|weekday|monday|tuesday|"
                            r"wednesday|thursday|friday|saturday|sunday|\d+\s+(?:hours?|minutes?))|each\s+(?:day|morning|"
                            r"week)|daily|weekly|when\s+a\s+(?:file|mail)\s+(?:arrives|lands|comes))\b")),
    ("git", re.compile(r"(?i)\b(git|github|gitlab|repo|repository|pull\s+request|merge\s+request|commit|branch|"
                       r"workflow|issues?)\b")),
    ("screen", re.compile(r"(?i)\b(screen|screenshot|picture|photo|image)\b")),
    ("computer", re.compile(r"(?i)\b(volume|mute|brightness|wi-?fi|display|resolution|clipboard|open\s+(?:the\s+)?"
                            r"(?:app|terminal|files|writer|calc|editor|thunderbird|firefox))\b")),
    ("commands", re.compile(r"(?i)\b(command|terminal|disk\s+space|free\s+space|installed|process(?:es)?|uptime)\b")),
    ("web", re.compile(r"(?i)\b(search|look\s+(?:it\s+)?up|google\s+it|website|web\s*page|https?://\S+|www\.\S+)\b")),
    ("news", re.compile(r"(?i)\b(news|headlines?)\b")),
    ("google", re.compile(r"(?i)\b(google\s+(?:docs?|sheets?|slides|drive|calendar|contacts)|microsoft|outlook|"
                          r"onedrive|zoom)\b")),
    ("tasks", re.compile(r"(?i)\b(remember|my\s+tasks|what\s+needs\s+me|open\s+tasks|skill)\b")),
    ("apis", re.compile(r"(?i)\b(api|apis|mcp)\b")),
]
# Verbs that name one tool: these come before whole groups when the list is nearly full.
TOOL_HINTS = [
    ("move_file", re.compile(r"(?i)\bmove\b.*(?:" + _PATH + r"|\bfiles?\b|\bfolder\b|\binto\b)")),
    ("rename_file", re.compile(r"(?i)\brename\b")),
    ("trash_file", re.compile(r"(?i)\b(delete|trash|bin|throw\s+away)\b")),
    ("make_folder", re.compile(r"(?i)\b(make|create|new)\s+(?:a\s+)?folder\b")),
    ("edit_file", re.compile(r"(?i)\b(change|replace|fix|edit)\b.*(?:" + _PATH + r")")),
    ("write_file", re.compile(r"(?i)\bsave\b.*\b(file|as|to)\b")),
    ("calendar_move", re.compile(r"(?i)\b(move|reschedule|postpone|push\s+back)\b.*\b(meeting|appointment|event|call)\b")),
    ("respond_invite", re.compile(r"(?i)\b(accept|decline)\b|\binvit(?:e|ation)\b")),
    ("routine_change", re.compile(r"(?i)\b(pause|resume|stop|delete|change)\b.*\broutine\b")),
    ("mail_draft", re.compile(r"(?i)\b(reply|draft|e-?mail\s+(?:it|this|him|her|them)|send\s+(?:it|this|a\s+mail))\b")),
    ("find_contact", re.compile(r"(?i)\b(address\s+of|contact|e-?mail\s+address)\b")),
    ("run_command", re.compile(r"(?i)\b(command|terminal|disk\s+space|free\s+space)\b")),
    ("read_web_page", re.compile(r"(?i)https?://|\bwww\.")),
    ("get_weather", re.compile(r"(?i)\b(weather|forecast|temperature|rain)\b")),
]
MAX_MCP_ALWAYS = 4      # a few MCP tools the user added come with general asks; more come by name or more_tools

MORE_TOOLS_DEF = {"type": "function", "function": {
    "name": "more_tools",
    "description": "Get tools that aren't in your list yet, for your next step. need: what you need them for.",
    "parameters": {"type": "object", "properties": {"need": {"type": "string", "enum": sorted(GROUPS)}},
                   "required": ["need"]}}}


def new_tools(fn, string):
    """Tools this module adds to aiosd's TOOLS (more_tools is added per task, see select)."""
    return [fn("calculate", calc.TOOL_DESC, {"expression": string}, ["expression"])]


TOOL_WORDS = {"calculate": "Calculator"}
LOCAL = ("calculate", "more_tools")          # answered here: no card, nothing outside is read or changed


def _name(t):
    return t["function"]["name"]


def _group_of(name):
    if name.startswith("mcp__"):
        return "apis"
    for g, names in GROUPS.items():
        if name in names:
            return g
    return None


def hinted_groups(text):
    return [g for g, rx in HINTS if rx.search(text or "")]


def _mcp_named(t, text):
    """An MCP tool whose server or tool name the ask mentions."""
    desc = t["function"].get("description", "")
    m = re.match(r"\[([^\]]{1,60})\]", desc)
    words = [m.group(1)] if m else []
    words += [w for w in _name(t).split("__")[1:] if len(w) > 2]
    low = (text or "").lower()
    return any(w.lower().replace("_", " ") in low or w.lower() in low for w in words)


def select(kind, full, text="", carry=(), added=(), apis_on=False):
    """The tools for one ask: the core set, the kind's set, what the ask's words add, the tools this task used
    before (carry) and groups the model asked for (added), in the full list's order, at most MAX_TOOLS (core, kind
    and asked-for groups always fit). `full` is the list after any route took tools out on purpose."""
    k = kind if kind in KIND_TOOLS else "general"
    have = {_name(t) for t in full}
    must = [n for n in CORE if n in have or n == "more_tools"]
    must += [n for n in KIND_TOOLS[k] if n in have]
    for g in added:
        must += [n for n in GROUPS.get(g, ()) if n in have]
        if g == "apis":
            must += [_name(t) for t in full if _name(t).startswith("mcp__")]
    nice = [n for n, rx in TOOL_HINTS if rx.search(text or "")] + list(carry)
    for g in hinted_groups(text):
        if g == "apis":
            nice += ["call_api"] + [_name(t) for t in full if _name(t).startswith("mcp__")]
        else:
            nice += list(GROUPS[g])
    nice += [_name(t) for t in full if _name(t).startswith("mcp__") and _mcp_named(t, text)]
    if k == "general":
        if apis_on:
            nice.append("call_api")
        nice += [_name(t) for t in full if _name(t).startswith("mcp__")][:MAX_MCP_ALWAYS]
    want = list(dict.fromkeys(must))
    for n in dict.fromkeys(nice):
        if n in have and n not in want and len(want) < MAX_TOOLS:
            want.append(n)
    keep = set(want)
    out = [t for t in full if _name(t) in keep]
    if "more_tools" in keep and "more_tools" not in have:
        out.append(MORE_TOOLS_DEF)
    return out


# ---------------------------------------------------------------- A8: what the model is sent
_OK_SENTENCE = re.compile(r"\s*(?:Needs the user's OK(?: for (?:the folder|a file)|, like reading a file)?|Asks the user(?: each time)?|"
                          r"Usually asks the user first|Asks the user with a card)\.(?=\s|$)")


def strip_ok(desc):
    """A tool's description without "Needs the user's OK." and the like (said once in the system prompt)."""
    return _OK_SENTENCE.sub("", desc or "").strip()


def wire(tools):
    """The tool list as llama-server and the cloud get it: OpenAI-style, with the OK sentences taken out."""
    out = []
    for t in tools:
        f = dict(t["function"])
        f["description"] = strip_ok(f.get("description", ""))
        out.append({"type": "function", "function": f})
    return out


TOOL_NOTE = ("About your tools: most of them show the user a card and wait for their OK, so call them without asking "
             "in words first. Use calculate for every sum, percentage or date. If a tool you need isn't in your list, "
             "call more_tools with what you need it for. If a tool found nothing, try other words or another tool "
             "once, then ask the user with ask_user; never repeat the same call.")
EXAMPLES = {
    "mail": ['"Did Dana answer about the invoice?" -> mail_search {"query": "Dana invoice"}, then mail_read {"id": <id '
             'from the results>}.',
             'A mail offers two times and the user hasn\'t picked one -> ask_user which one, before calendar_add.'],
    "files": ['"When is the deadline in my brief?" (no path given) -> find_files {"folder": "~/Documents", "name": '
              '"brief"}, then read_file the best match.',
              '"Total the Amount column in ~/Documents/x.csv" -> read_file, then calculate with the numbers you read.'],
    "general": ['"Weather in Yangon tomorrow?" -> get_weather {"place": "Yangon", "days": 2}.',
                '"Who won the last F1 race?" -> web_search {"query": "latest Formula 1 race winner"}, then answer and '
                'say where it came from.'],
    "news": ['"What\'s new in AI?" -> news_headlines {"topic": "AI"}; if it has nothing, web_search.'],
    "site": ['"What are the fees on example.org?" -> read_web_page {"url": "https://example.org"}, then answer from '
             'the page.'],
    "system": ['"How much disk space is free?" -> run_command {"command": "df -h"}.',
               '"Turn the volume down a bit" -> set_volume {"level": 30}.'],
    "write": ['"Write a 100-word bio" -> write it yourself in the answer, no tool. Save it to a file only when asked '
              '(write_file).'],
}


def system_extra(kind, tools, followup_kind=None):
    """Lines after the fixed part of the system prompt: the tool note and the kind's worked examples (only those
    whose tools were sent). A follow-up sorted as another kind says so, so an earlier kind's note doesn't hold."""
    names = {_name(t) for t in tools}
    out = [TOOL_NOTE]
    ex = [e for e in EXAMPLES.get(kind if kind in KIND_TOOLS else "general", [])
          if all(n in names for n in re.findall(r"\b([a-z]+_[a-z_]+)\b", e) if _group_of(n) or n in LOCAL)]
    if ex:
        out.append("Examples:\n" + "\n".join("- " + e for e in ex))
    if followup_kind and followup_kind in intent.KINDS:
        out.append(f"The user's newest message is a follow-up about: {intent.LABEL[followup_kind]} "
                   f"({intent.WHERE[followup_kind].lower()}). Work that way for it.")
    return "\n\n" + "\n".join(out)


# ---------------------------------------------------------------- #93: the kind of this turn
def _user_turns(task):
    return [t for t in (task.turns or []) if t.get("role") == "user"]


_EMAIL_ADDR = re.compile(r"\b([\w.+-]+)@(?:[\w-]+\.)+[A-Za-z]{2,}\b")


def turn_kind(task, text, complete=None):
    """The kind for this turn. The first turn keeps the kind the routes sorted (task.ask_kind). A new message from
    the user in the same task is sorted again: word rules first, the model only when they say general. A run that
    started on its own, "Try again" and a kind the user picked with Change keep the task's kind."""
    first = getattr(task, "ask_kind", None)
    turns = _user_turns(task)
    if len(turns) <= 1:
        return first if first in intent.KINDS else intent.guess_kind(text)
    label = str(turns[-1].get("label") or "")
    unattended = getattr(task, "unattended", None)
    if (first in intent.KINDS and (label.startswith("You changed it to") or (callable(unattended) and unattended())
                                   or text.strip() == str(turns[0].get("text") or "").strip())):
        return first
    # An e-mail address in a reply ("email it to dana@example.com") names a person, not a site to open.
    text = _EMAIL_ADDR.sub(lambda m: m.group(1), text)
    k = intent.guess_kind(text)
    if k == "general" and complete is not None:
        try:
            k = intent.sort_ask_how(text, complete)[0]
        except Exception:  # noqa: BLE001
            k = "general"
    return k


def prepare(agent, task, full, complete=None, local=True):
    """Pick this turn's tools (task._tools), keeping the full list for A2b. Called by Agent.chat."""
    import routes
    apis_on = False
    try:
        apis_on = bool(agent.svc.conns.data.get("apis"))
    except Exception:  # noqa: BLE001
        pass
    # v0.8.2 (A4 with A2): one pick per message from the person. The model turns inside one message (a tool call,
    # its result, the next call) get the same list, byte for byte, so the engine reuses the prompt it already read;
    # only more_tools (task._tools_added) or a new message changes it.
    key = (len(_user_turns(task)), tuple(getattr(task, "_tools_added", ()) or ()), apis_on, bool(local))
    if getattr(task, "_tools_key", None) == key and getattr(task, "_tools", None) is not None:
        return task._tools
    text = (_user_turns(task)[-1].get("text") if _user_turns(task) else None) or task.prompt or ""
    kind = turn_kind(task, text, complete)
    first = getattr(task, "ask_kind", None)
    task._turn_kind = kind
    followup = len(_user_turns(task)) > 1
    if not followup:
        task._first_drop = set(getattr(task, "_route_drop", None) or ())
    elif kind != first:
        # #93: tools a route took out for the first ask's kind come back for a follow-up of another kind; a writing
        # follow-up still leaves web search out unless it asks for a search.
        task._route_drop = set()
        if kind == "write" and not routes.SEARCH_ASK.search(text):
            task._route_drop = {"web_search"}
    else:
        fd = getattr(task, "_first_drop", None)
        task._route_drop = set(fd) if fd is not None else set(getattr(task, "_route_drop", None) or ())
    full = routes.tools_for(task, full)
    task._tools_full = full
    if not local:                       # the cloud: its memory is large, it gets the whole list
        task._tools = list(full)
        task._toolset = {"kind": kind, "sent": len(full), "of": len(full)}
        task._tools_key = key
        return task._tools
    carry = [n for n in getattr(task, "_tools_called", ()) if n not in LOCAL]
    sel = select(kind, full, text, carry=carry, added=getattr(task, "_tools_added", ()), apis_on=apis_on)
    task._tools = sel
    task._tools_key = key
    task._toolset = {"kind": kind, "sent": len(sel), "of": len(full)}
    if followup and kind != first:
        task.step(f"Your reply is about {intent.LABEL[kind].lower()}, so the AI got the tools for that")
    task.step(f"Gave the AI {len(sel)} of {len(full)} tools, the ones a {intent.LABEL[kind].lower()} ask needs "
              "(it can ask for more)")
    return sel


def followup_kind(task):
    k = getattr(task, "_turn_kind", None)
    return k if len(_user_turns(task)) > 1 and k and k != getattr(task, "ask_kind", None) else None


# ---------------------------------------------------------------- A2b: a tool that wasn't sent
def restore(task, call):
    """The model called a real tool that wasn't in its list: bring it back (it then runs through every usual check).
    A made-up tool, or one a route took out on purpose, isn't brought back. True when it was."""
    name = (call.get("function") or {}).get("name") or ""
    tools = task._tools or []
    if any(_name(t) == name for t in tools):
        return False
    t = next((t for t in (getattr(task, "_tools_full", None) or []) if _name(t) == name), None)
    if t is None:
        return False
    task._tools = list(tools) + [t]
    task.step(f"The AI asked for {name}, which wasn't in its list, so it was brought back (with the usual checks)")
    return True


def more_tools(task, args):
    need = str((args or {}).get("need") or "").strip().lower()
    g = need if need in GROUPS else next((x for x, w in GROUP_WORDS.items() if need and need in w), None)
    if g is None:
        return "No such group. Ask for one of: " + ", ".join(f"{k} ({v})" for k, v in GROUP_WORDS.items()) + "."
    full = getattr(task, "_tools_full", None) or []
    names = [n for n in GROUPS[g] if any(_name(t) == n for t in full)]
    if g == "apis":
        names += [_name(t) for t in full if _name(t).startswith("mcp__")]
    have = {_name(t) for t in (task._tools or [])}
    new = [n for n in names if n not in have]
    task._tools_added = tuple(dict.fromkeys(tuple(getattr(task, "_tools_added", ())) + (g,)))
    if not names:
        return f"There are no tools for {GROUP_WORDS[g]} on this computer right now (they may be switched off)."
    if not new:
        return f"You already have the tools for {GROUP_WORDS[g]}: {', '.join(names)}."
    task._tools = list(task._tools or []) + [t for t in full if _name(t) in new]
    task.step(f"The AI asked for the tools for {GROUP_WORDS[g]}: {', '.join(new)}")
    return f"Added for your next step: {', '.join(new)}. Call them now."


# ---------------------------------------------------------------- #108: an identical empty call, repeated
_EMPTY = re.compile(r"(?is)^\s*$|^\s*(?:no\s+(?:mail|events?|files?|results?|matches|contacts?|one\s+by\s+that\s+name|"
                    r"headlines?)\b|nothing\s+(?:was\s+)?found|no\s+files\s+matched|found\s+(?:0|no|nothing)\b|"
                    r"\(?(?:the\s+\w+\s+tool\s+)?gave\s+no\s+result|\(?no\s+result)")


def is_empty(result):
    """A tool result that found nothing ("No mail found.", "No results.", or nothing at all), also inside the
    "<<< ... >>>" wrapper that outside text comes in."""
    r = str(result or "")
    m = re.search(r"<<<\s*(.*?)\s*>>>", r, re.S)
    inner = m.group(1) if m else r
    return len(inner) < 400 and bool(_EMPTY.search(inner))


def call_key(call):
    f = call.get("function") or {}
    try:
        args = json.loads(f.get("arguments") or "{}")
    except (TypeError, ValueError):
        args = f.get("arguments")
    if isinstance(args, dict):
        args = {k: (" ".join(v.lower().split()) if isinstance(v, str) else v) for k, v in args.items() if v not in ("", None)}
    return (f.get("name") or "") + " " + json.dumps(args, sort_keys=True, default=str)


AGAIN_NOTE = ("Not run again: this exact call already came back with nothing, and the same call gives the same. "
              "Try other words or another tool once, or ask the user with ask_user.")


class Repeats:
    """Tracks identical calls that came back empty, within one task turn."""

    def __init__(self):
        self.empty = {}         # key -> times it was asked for after coming back empty

    def before(self, call):
        """None: run it. "again": the first repeat (not run; the model gets AGAIN_NOTE). "ask": a second repeat."""
        k = call_key(call)
        if k not in self.empty:
            return None
        self.empty[k] += 1
        return "again" if self.empty[k] == 1 else "ask"

    def after(self, call, result):
        k = call_key(call)
        if is_empty(result):
            self.empty.setdefault(k, 0)
        else:
            self.empty.pop(k, None)


def _repeats(task):
    r = getattr(task, "_repeats", None)
    turn = len(_user_turns(task))
    if r is None or getattr(task, "_repeats_turn", None) != turn:
        r = task._repeats = Repeats()
        task._repeats_turn = turn
    return r


def _what(call):
    f = call.get("function") or {}
    try:
        args = json.loads(f.get("arguments") or "{}")
    except (TypeError, ValueError):
        args = {}
    words = " ".join(str(v) for v in (args.values() if isinstance(args, dict) else []) if isinstance(v, (str, int)))
    return f"{f.get('name', '')}" + (f" for “{words[:80]}”" if words else "")


def before_call(agent, task, call):
    """None to run the call, else the tool result the model gets instead (the call isn't run)."""
    st = _repeats(task).before(call)
    if st is None:
        return None
    what = _what(call)
    if st == "again":
        task.step(f"Didn't run {what} again: it already found nothing")
        return AGAIN_NOTE
    task.step(f"The AI kept repeating {what}, which found nothing, so it stopped and asks you instead")
    unattended = getattr(task, "unattended", None)
    if callable(unattended) and unattended():
        return ("Stop repeating this call: it found nothing twice. Don't call it again. Finish now: tell the user what "
                "you looked for, that nothing was found, and what they could tell you so you can find it.")
    q = (f"I looked with {what} and found nothing, twice. Can you tell me more, for example other words to search "
         "for, or where it is?")
    res = agent.tool(task, {"id": "repeat-ask", "function": {"name": "ask_user",
                                                            "arguments": json.dumps({"question": q})}})
    return f"[Svareon asked the user for you, because the same call kept finding nothing.] {res}"


def after_call(task, call, result):
    _repeats(task).after(call, result)
    name = (call.get("function") or {}).get("name") or ""
    called = list(getattr(task, "_tools_called", ()) or ())
    if name and name not in called:
        task._tools_called = called + [name]


# ---------------------------------------------------------------- local tools (no card, nothing outside)
def run_local(agent, task, name, args):
    if name == "calculate":
        return calc.tool(task, args)
    if name == "more_tools":
        return more_tools(task, args)
    return f"Unknown tool {name}."


# ---------------------------------------------------------------- #92: the budget
CHARS_PER_TOKEN = 3.2       # a little under what Qwen's tokenizer gives for English and JSON, so estimates run high
MSG_OVERHEAD = 6            # role markers and separators per message
TOOLS_OVERHEAD = 140        # the chat template's words around the tool list
CUT = "\n[... {n} characters cut to fit the model's memory ...]\n"


def est_tokens(text):
    return int(math.ceil(len(text or "") / CHARS_PER_TOKEN))


def tools_tokens(tools):
    if not tools:
        return 0
    return est_tokens(json.dumps(wire(tools), ensure_ascii=False)) + TOOLS_OVERHEAD


def tools_chars(task):
    """The tool list's size in characters, for Agent.history_messages (which counts characters)."""
    t = getattr(task, "_tools", None)
    return int(tools_tokens(t) * CHARS_PER_TOKEN) if t else 0


def msg_tokens(m):
    n = est_tokens(m.get("content") if isinstance(m.get("content"), str) else json.dumps(m.get("content") or ""))
    for c in m.get("tool_calls") or []:
        f = c.get("function") or {}
        n += est_tokens(f.get("name", "")) + est_tokens(f.get("arguments", "")) + 8
    return n + MSG_OVERHEAD


def count(messages, tools=None):
    """Tokens a request would take: every message (system, history, ask, tool calls and results) and the tools."""
    return sum(msg_tokens(m) for m in messages) + tools_tokens(tools)


def _shorten(text, keep):
    """Keep the head (two thirds) and the tail of text, at most `keep` characters plus the cut marker."""
    if len(text) <= keep:
        return text
    keep = max(200, keep)
    head, tail = text[:keep * 2 // 3], text[-(keep // 3):]
    return head + CUT.format(n=len(text) - len(head) - len(tail)) + tail


def fit(messages, tools, ctx, reserve, scale=1.0):
    """Shorten what was sent until the request fits ctx - reserve tokens. Changes messages in place. Order: older
    tool results, then the newest tool result, then the ask's long text (what it read in), then older turns. The
    system prompt and the newest user words are never cut. -> (tokens before, tokens after, limit)."""
    limit = int((ctx - reserve) / max(1.0, scale))
    before = count(messages, tools)
    total = before
    if total <= limit:
        return before, total, limit
    last_user = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1)
    tool_idx = [i for i, m in enumerate(messages) if m.get("role") == "tool"]
    passes = [(tool_idx[:-1], 1500), (tool_idx[-1:], 2500), (tool_idx, 700), ([last_user] if last_user > 0 else [], 3000),
              ([i for i in range(1, len(messages)) if i != last_user and messages[i].get("role") in ("user", "assistant")
                and i < last_user], 600), (tool_idx + ([last_user] if last_user > 0 else []), 300)]
    for idx, keep in passes:
        for i in idx:
            if total <= limit:
                break
            c = messages[i].get("content")
            if not isinstance(c, str) or len(c) <= keep:
                continue
            over_chars = int((total - limit) * CHARS_PER_TOKEN) + 64
            new = _shorten(c, max(keep, len(c) - over_chars))
            if i == last_user and len(new) < len(c):
                # the user's own words (before what was read in) stay whole
                head = c.split("\n\n", 1)[0]
                if len(head) < len(new) and not new.startswith(head):
                    new = head + "\n\n" + _shorten(c[len(head):], max(200, len(new) - len(head)))
            messages[i] = dict(messages[i], content=new)
            total = count(messages, tools)
        if total <= limit:
            break
    return before, total, limit


class ContextTooLong(RuntimeError):
    """llama-server refused the prompt for being longer than its memory (not a tools problem)."""

    def __init__(self, message, n_prompt=None, n_ctx=None):
        super().__init__(message)
        self.n_prompt, self.n_ctx = n_prompt, n_ctx


_CTX_RX = re.compile(r"(?i)exceed_context_size|exceeds?\s+the\s+available\s+context|context\s+(?:size|length|window)\s+"
                     r"(?:exceeded|is\s+too\s+small)|larger\s+than\s+the\s+(?:max\s+)?context|prompt\s+is\s+too\s+long|"
                     r"too\s+many\s+tokens|n_ctx_slot|input\s+is\s+too\s+large")


def context_error(code, body):
    """A ContextTooLong when llama-server's error says the prompt didn't fit, else None."""
    text = body or ""
    n_prompt = n_ctx = None
    try:
        err = json.loads(text).get("error")
        if isinstance(err, dict):
            n_prompt, n_ctx = err.get("n_prompt_tokens"), err.get("n_ctx")
            if err.get("type") == "exceed_context_size_error":
                return ContextTooLong(err.get("message") or "exceed_context_size_error", n_prompt, n_ctx)
            text = str(err.get("message") or "")
    except (ValueError, AttributeError):
        pass
    if code in (400, 413, 500) and _CTX_RX.search(text):
        return ContextTooLong(text[:300], n_prompt, n_ctx)
    return None


TOO_LONG = ("This ask, with what it read, is too long for the AI's memory, even after shortening it. Try a shorter "
            "ask, or ask about one part of the file or page at a time.")


def model_turn(agent, task, messages, use_tools):
    """Agent.model_turn with the budget: fit the prompt first; on llama-server's context error, shorten more and
    send again with the tools kept (#91), at most twice."""
    if getattr(task, "cloud", None):
        return agent.model_turn(task, messages, use_tools)
    rt = agent.svc.runtime
    ctx = int(rt.ctx())
    reserve = int(agent.svc.store.setting("max_tokens", 1024)) + 64
    tools = (task._tools or None) if use_tools else None
    tighter = 1.0
    for attempt in range(3):
        before, after, limit = fit(messages, tools, ctx, reserve, scale=getattr(task, "_tok_scale", 1.0) * tighter)
        task.ctx_pct = min(100, int(after * 100 / max(1, ctx)))
        task._budget = {"tokens": after, "before": before, "limit": limit, "ctx": ctx, "tools": tools_tokens(tools)}
        if after < before:
            task.step(f"Shortened what the AI read to fit its memory (about {before:,} to {after:,} of {ctx:,} tokens)")
        try:
            return agent.model_turn(task, messages, use_tools)
        except ContextTooLong as e:
            if attempt == 2 or task.cancelled:
                raise RuntimeError(TOO_LONG) from None
            if e.n_ctx:
                ctx = min(ctx, int(e.n_ctx))
            if e.n_prompt and after:
                task._tok_scale = max(getattr(task, "_tok_scale", 1.0), float(e.n_prompt) / max(1, after))
            tighter *= 1.25
            task.step("The prompt was too long for the AI's memory, so I shortened it and sent it again (tools "
                      "stay on)")


# ---------------------------------------------------------------- figures for the report and tests
def kind_figures(all_tools, system, kind, text=""):
    """(tokens with every tool, tokens with this kind's tools, number sent) for one first turn of a kind."""
    sel = select(kind, all_tools, text)
    sys_all = [{"role": "system", "content": system}, {"role": "user", "content": text or "x"}]
    sys_sel = [{"role": "system", "content": system + system_extra(kind, sel)}, {"role": "user", "content": text or "x"}]
    return count(sys_all, all_tools), count(sys_sel, sel), len(sel)
