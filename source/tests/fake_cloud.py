#!/usr/bin/env python3
"""A stand-in for the Anthropic and OpenAI APIs, for testing cloud mode without the internet.

  fake_cloud.py <port> <log dir>

Accepts the key "good-key" only. "SCN cloudfile <path>" asks to read a file, then
answers with what it read; anything else gets "Hello from the cloud."
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT, LOG = int(sys.argv[1]), sys.argv[2]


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

    def who(self):
        if self.headers.get("x-api-key"):
            return "anthropic", self.headers["x-api-key"]
        return "openai", (self.headers.get("Authorization") or "").replace("Bearer ", "")

    def do_GET(self):
        prov, key = self.who()
        if key != "good-key":
            return self.send({"error": {"message": "invalid x-api-key"}}, 401)
        if self.path.startswith("/v1/models"):
            if prov == "anthropic":
                return self.send({"data": [{"id": "test-claude-b", "display_name": "Test Claude B"},
                                           {"id": "test-claude-a", "display_name": "Test Claude A"}]})
            return self.send({"data": [{"id": "whisper-1", "created": 3}, {"id": "gpt-test-1", "created": 1},
                                       {"id": "gpt-test-2", "created": 2}]})
        self.send({"error": "nf"}, 404)

    def stream(self, events):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        for ev in events:
            self.wfile.write(b"data: " + json.dumps(ev).encode() + b"\n\n")
        self.wfile.flush()
        self.close_connection = True

    def do_POST(self):
        prov, key = self.who()
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        with open(os.path.join(LOG, f"{prov}-last.json"), "w") as f:
            json.dump({"body": body, "version": self.headers.get("anthropic-version")}, f)
        if key != "good-key":
            return self.send({"error": {"message": "invalid key"}}, 401)
        if prov == "anthropic":
            msgs = body["messages"]
            first = msgs[0]["content"][0]["text"]
            results = [b for m in msgs if m["role"] == "user" for b in m["content"] if b.get("type") == "tool_result"]
            if first.startswith("SCN cloudfile") and not results:
                path = first.split()[2]
                return self.stream([
                    {"type": "message_start", "message": {}},
                    {"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "tu1", "name": "read_file", "input": {}}},
                    {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": "{\"path\": "}},
                    {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": json.dumps(path) + "}"}},
                    {"type": "content_block_stop", "index": 0},
                    {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 9}},
                    {"type": "message_stop"}])
            text = ("Cloud read: " + str(results[-1]["content"])[:200]) if results else "Hello from the cloud."
            return self.stream([
                {"type": "message_start", "message": {}},
                {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
                {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text[:6]}},
                {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text[6:]}},
                {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 5}},
                {"type": "message_stop"}])
        text = "Hello from the other cloud."
        return self.stream([{"choices": [{"delta": {"content": text[:5]}}]}, {"choices": [{"delta": {"content": text[5:]}}]},
                            {"choices": [], "usage": {"completion_tokens": 4}}])


ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
