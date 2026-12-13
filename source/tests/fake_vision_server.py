#!/usr/bin/env python3
"""A stand-in for llama-server with a vision model (--mmproj): answers /health and an OpenAI-style
/v1/chat/completions that must carry an image as a base64 data URL and the --api-key as a bearer token.
FAKE_VISION_ARGS: write the arguments there as JSON. Licensed under the Apache License, Version 2.0.
"""
import base64
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

a = sys.argv[1:]
port = int(a[a.index("--port") + 1])
key = a[a.index("--api-key") + 1] if "--api-key" in a else ""
for need in ("-m", "--mmproj"):
    if need not in a or not os.path.isfile(a[a.index(need) + 1]):
        sys.stderr.write(f"error: {need} file missing\n")
        sys.exit(1)
if os.environ.get("FAKE_VISION_ARGS"):
    with open(os.environ["FAKE_VISION_ARGS"], "w") as f:
        json.dump(a, f)


class H(BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/health":
            return self.send(200, {"status": "ok"})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.headers.get("Authorization") != f"Bearer {key}":
            return self.send(401, {"error": {"message": "Invalid API Key"}})
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        parts = d["messages"][-1]["content"]
        img = next(p["image_url"]["url"] for p in parts if p.get("type") == "image_url")
        text = next(p["text"] for p in parts if p.get("type") == "text")
        head, data = img.split(",", 1)
        raw = base64.b64decode(data)
        kind = "PNG" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "other"
        ans = f"A {kind} picture of {len(raw)} bytes ({head.split(';')[0][5:]}). You asked: {text[:40]}"
        self.send(200, {"choices": [{"message": {"role": "assistant", "content": ans}}]})


ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
