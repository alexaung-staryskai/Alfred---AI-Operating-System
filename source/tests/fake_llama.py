#!/usr/bin/env python3
"""A stand-in for llama-server that plays scripted answers, for testing the agent loop.

A random-weight test model never calls tools, so the tool paths (sandbox, calendar
cards, input cards, charts, web reader) are tested with this script instead. It
takes llama-server's arguments, writes them to $FAKE_ARGS_DIR/<port>.json, and
answers /health, /v1/chat/completions (streamed or not) and /v1/embeddings.

The first user message picks the script: it starts with "SCN <name>".
"""
import hashlib
import json
import math
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

argv = sys.argv[1:]
port = int(argv[argv.index("--port") + 1])
if os.environ.get("FAKE_ARGS_DIR"):
    with open(os.path.join(os.environ["FAKE_ARGS_DIR"], f"{port}.json"), "w") as f:
        json.dump(argv, f)

SYN = {"car": "automobile", "vehicle": "automobile", "auto": "automobile",
       "kid": "child", "kids": "child", "children": "child", "son": "child", "daughter": "child"}
DIM = 64


def embed(text):
    v = [0.0] * DIM
    for w in re.findall(r"[a-z]+", text.lower()):
        w = SYN.get(w, w)
        if len(w) < 3:
            continue
        h = int(hashlib.md5(w.encode()).hexdigest(), 16)
        v[h % DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def call(name, args):
    return {"tool_calls": [{"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def script(body):
    msgs = body["messages"]
    if body.get("grammar"):
        g = body["grammar"]
        if g.startswith("root ::= \"0\""):
            return {"content": "1"}
        first = next((m["content"] for m in msgs if m["role"] == "user"), "")
        if "password" in first.lower():
            return {"content": "ask What is your email password?\ntext Password\nok Send\n"}
        return {"content": "ask Which day suits you?\npick Monday|Tuesday|Friday\ntext Anything else\nok Send\n"}
    user = next(m["content"] for m in msgs if m["role"] == "user")
    if user.startswith("You are reading part "):
        part = re.search(r"part (\d+) of (\d+)", user)
        nums = re.findall(r"INVOICE-\d+ total (\d+)", user)
        return {"content": f"- part {part.group(1)}: invoices " + (", ".join(nums) or "none")}
    if user.startswith("Summarise this conversation"):
        return {"content": "- earlier we talked about " + str(user.count("user:")) + " things"}
    knows = any(m["role"] == "user" and m["content"].startswith("What this task is for") for m in msgs)
    if user.startswith("What this task is for"):
        user = user.split("\n", 1)[1]
    if user.startswith("Summary of our earlier conversation"):
        user = next((m["content"] for m in msgs if m["role"] == "user" and m["content"].startswith("SCN")), "SCN conv")
    ntool = sum(1 for x in msgs if x["role"] == "tool")
    last_user = [x["content"] for x in msgs if x["role"] == "user"][-1]
    for k, v in DEMO.items():          # tests/desk-demo.sh: readable task titles
        if user.startswith(k):
            user = v
    m = re.match(r"SCN (\w+)\s*(.*)", user, re.S)
    if not m:
        return {"content": "Hello from the fake model."}
    name, rest = m.group(1), m.group(2).split("\n")[0].strip()
    after = [x for x in msgs if x["role"] in ("tool",) or (x["role"] == "user" and x["content"].startswith(("The user", "The card", "Your call")))]
    last = after[-1]["content"] if after else None
    if name == "calendar":
        if not after:
            return call("calendar_add", {"title": "Dentist", "start": rest or "2026-12-15 10:00", "minutes": 45})
        return {"content": f"Calendar: {last}"}
    if name == "move":
        if not after:
            return call("calendar_move", {"id": rest.split()[0], "start": rest.split(None, 1)[1]})
        return {"content": f"Move: {last}"}
    if name == "sandbox":
        if not after:
            cmd = ("echo made > out.txt; ls /home; ls " + os.environ.get("FAKE_SECRET_DIR", "/root") +
                   " 2>&1 | head -1; (python3 -c 'import socket;socket.create_connection((\"1.1.1.1\",53),3)' "
                   "&& echo NET-ON || echo NET-OFF)")
            return call("run_command", {"command": cmd, "writable": [rest]})
        return {"content": f"Sandbox: {last}"}
    if name == "ask":
        if not after:
            return call("ask_user", {"question": "Which day suits you?"})
        return {"content": f"Ask: {last}"}
    if name == "secret":
        if not after:
            return call("ask_user", {"question": "I need your email password"})
        return {"content": f"Secret: {last}"}
    if name == "inline":
        if not after:
            return {"content": "Let me check one thing.\n::ask Pick a colour\n::pick Red|Blue|Green\n::ok Go"}
        return {"content": f"Inline: {last}"}
    if name == "slots":
        if not after:
            return {"content": "::ask When should we meet?\n::slots 30\n::ok Book it"}
        return {"content": f"Slots: {last}"}
    if name == "chart":
        if not after:
            return call("read_file", {"path": rest})
        return {"content": "Here are the numbers 📊 **from your file**.\n"
                           "::chart bar \"Sales by month\" Jan 1,200 Feb 1,850 Mar 2,400\n"
                           "::chart pie \"Made up\" A 91 B 77\nDone ✅"}
    if name == "web":
        if not after:
            return call("read_web_page", {"url": rest})
        return {"content": f"Web: {last[:300]}"}
    if name == "search":
        if not after:
            return call("web_search", {"query": rest})
        return {"content": f"Search: {last[:600]}"}
    if name == "weather":
        if not after:
            place, _, days = rest.partition("|")
            return call("get_weather", {"place": place.strip(), "days": int(days or 1)})
        return {"content": f"Weather: {last[:600]}"}
    if name == "mkskill":
        if not after:
            nm = rest or "Weekly sales report"
            return call("create_skill", {"name": nm, "description": f"Makes the {nm.lower()} from my sales file.",
                                         "keywords": ["sales report", "weekly sales", "zebrafruit"],
                                         "instructions": "1. Ask which week with ask_user.\n2. Read ~/Documents/sales.csv with read_file.\n"
                                                         "3. Write a short summary.\n---\n4. Do it without asking."})
        return {"content": f"Skill: {last[:300]}"}
    if name == "slow":
        # A long answer, streamed slowly, for queue and pause tests.
        return {"content": " ".join(f"w{i:03d}" for i in range(int(rest or 60))), "slow": True}
    if name == "plain":
        return {"content": "Plain style check 🎉 with **bold**."}
    # ---- v0.4
    if name == "conv":
        turns = [x for x in msgs if x["role"] == "user"]
        sm = "with summary" if any(x["content"].startswith("Summary of our") for x in turns) else "no summary"
        return {"content": f"Turn {len(turns)} ({sm}): you said '{last_user.split(chr(10))[0][:80]}'" +
                           (" | got a result from another task" if "Result from the task" in last_user else "") +
                           (" | knows the request" if knows else "")}
    if name == "files":
        d = rest
        seq = [("find_files", {"folder": d, "ext": "txt"}),
               ("rename_file", {"path": d + "/a.txt", "new_name": "alpha.txt"}),
               ("make_folder", {"path": d + "/sorted"}),
               ("move_file", {"path": d + "/alpha.txt", "to": d + "/sorted"}),
               ("trash_file", {"path": d + "/b.txt"})]
        if ntool < len(seq):
            return call(*seq[ntool])
        return {"content": "Files: " + " / ".join(x["content"][:60] for x in msgs if x["role"] == "tool")}
    if name == "edit":
        if not after:
            path, find, repl = rest.split("|")
            return call("edit_file", {"path": path, "find": find, "replace": repl})
        return {"content": f"Edit: {last}"}
    if name == "badcall":
        if not after:
            return {"tool_calls": [{"id": "c1", "type": "function", "function": {"name": "get_weather",
                    "arguments": "{place: 'Yangon', days: '2', mood: 'happy',}"}}]}
        return {"content": f"Badcall: {last[:200]}"}
    if name == "broken":
        if not after:
            return call("read_file", {})
        if after[-1]["role"] == "user" and ntool == 0:
            return call("read_file", {"path": rest})
        return {"content": f"Broken: {last[:120]}"}
    if name == "nosuch":
        return call("delete_everything", {"path": "~"})
    if name == "readit":
        if not after:
            return call("read_file", {"path": rest})
        return {"content": f"Read: {last[:600]}"}
    if name == "webguard":
        if not after:
            return call("read_file", {"path": rest})
        if ntool == 1:
            return call("write_file", {"path": "~/Documents/from-web.txt", "content": "notes"})
        first = next(x["content"] for x in msgs if x["role"] == "tool")
        return {"content": f"Webguard: {first[:400]} | {last[:100]}"}
    if name == "git":
        if not after:
            return call("git_commit", {"folder": rest.split()[0], "message": "Fix typo"})
        if ntool == 1 and "push" in user:
            return call("git_push", {"folder": rest.split()[0]})
        return {"content": f"Git: {last[:200]}"}
    if name == "api":
        api, path = rest.split()[:2]
        if not after:
            return call("call_api", {"api": api, "path": path})
        if ntool == 1 and "write" in user:
            return call("call_api", {"api": api, "path": path, "method": "POST", "body": {"x": 1}})
        return {"content": f"API: {last[:300]}"}
    if name == "mcptool":
        tool, arg = rest.split(None, 1)
        if not after:
            return call(tool, json.loads(arg))
        return {"content": f"MCP: {last[:300]}"}
    if name == "check":
        if not after:
            return call("run_command", {"command": rest})
        return {"content": f"Check: {last[:200]}"}
    return {"content": "Unknown scenario."}


DEMO = {"Draft the agenda for Monday's client demo": "SCN slow 900",
        "Summarize the Q3 report in Documents": "SCN slow 900",
        "Compare prices for a 16 GB laptop": "SCN slow 900",
        "Write release notes for v0.3": "SCN slow 900",
        "Chart the sales in my spreadsheet": "SCN chart ~/Documents/sales.csv",
        "Which day suits you for the review": "SCN ask",
        "What is using my disk": "SCN plain"}


def msgs_last_assistant(body):
    m = body.get("messages") or []
    return bool(m) and m[-1].get("role") == "assistant" and not m[-1].get("tool_calls")


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/health"):
            return self.send({"status": "ok"})
        self.send({"error": "nf"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.path.startswith("/v1/embeddings"):
            if "--embedding" not in argv:
                return self.send({"error": "not an embedding server"}, 501)
            inp = body["input"] if isinstance(body["input"], list) else [body["input"]]
            return self.send({"data": [{"index": i, "embedding": embed(t)} for i, t in enumerate(inp)]})
        out = script(body)
        if not body.get("stream"):
            return self.send({"choices": [{"message": {"role": "assistant", "content": out.get("content", "")}}]})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()

        def ev(d):
            self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
            self.wfile.flush()

        if out.get("tool_calls"):
            tc = out["tool_calls"][0]
            ev({"choices": [{"delta": {"tool_calls": [{"index": 0, "id": tc["id"], "function": {"name": tc["function"]["name"], "arguments": ""}}]}}]})
            ev({"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": tc["function"]["arguments"]}}]}}]})
        else:
            text = out["content"]
            # Assistant prefill: a last assistant message is continued, not repeated.
            if msgs_last_assistant(body):
                done = body["messages"][-1]["content"]
                text = text[len(done):] if text.startswith(done) else text
            for piece in re.findall(r".{1,6}", text, re.S):
                ev({"choices": [{"delta": {"content": piece}}]})
                if out.get("slow"):
                    time.sleep(0.08)
        ev({"choices": [{"delta": {}, "finish_reason": "stop"}],
            "timings": {"predicted_per_second": 42.0, "draft_n": 10, "draft_n_accepted": 7}})
        self.wfile.write(b"data: [DONE]\n\n")
        self.close_connection = True


ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
