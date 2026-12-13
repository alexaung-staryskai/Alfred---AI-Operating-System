"""Cloud mode: send a task to Claude (Anthropic) or ChatGPT (OpenAI) with the user's own key.

Off by default. Local models stay the default; cloud mode is a switch in Settings > AI and models.
The key is saved in a file only the user's account can read (mode 0600). Nothing here
picks a model on its own: after the key is checked, the provider's own model list is
read and the user chooses one in Settings.

Both providers are spoken to in their own format. Messages and tool calls inside
aiosd stay in the OpenAI chat format; this module translates for Anthropic.

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import socket
import urllib.error
import urllib.request

PROVIDERS = {
    "anthropic": {"name": "Claude (Anthropic)", "models_url": "https://api.anthropic.com/v1/models?limit=100",
                  "chat_url": "https://api.anthropic.com/v1/messages"},
    "openai": {"name": "ChatGPT (OpenAI)", "models_url": "https://api.openai.com/v1/models",
               "chat_url": "https://api.openai.com/v1/chat/completions"},
}
# Tests point these at a stand-in server (tests/fake_cloud.py); nothing else sets them.
for _k, _env in (("anthropic", "AIOS_CLOUD_TEST_ANTHROPIC"), ("openai", "AIOS_CLOUD_TEST_OPENAI")):
    if os.environ.get(_env, "").startswith("http://127.0.0.1:"):
        _base = os.environ[_env].rstrip("/")
        PROVIDERS[_k] = dict(PROVIDERS[_k], models_url=_base + "/v1/models",
                             chat_url=_base + ("/v1/messages" if _k == "anthropic" else "/v1/chat/completions"))
ANTHROPIC_VERSION = "2023-06-01"
# OpenAI's list also holds speech, image and embedding models; only chat models are offered.
_OPENAI_SKIP = ("audio", "realtime", "image", "tts", "transcribe", "search", "embedding", "moderation",
                "whisper", "dall-e", "davinci", "babbage", "instruct")


class CloudOffline(Exception):
    """The provider could not be reached (no internet, DNS, timeout)."""


class CloudError(Exception):
    """The provider answered with an error (bad key, no credit, bad request)."""


class Keys:
    def __init__(self, path):
        self.path = path

    def _read(self):
        try:
            with open(self.path) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def get(self, provider):
        return self._read().get(provider, "")

    def has(self, provider):
        return bool(self.get(provider))

    def set(self, provider, key):
        d = self._read()
        if key:
            d[provider] = key
        else:
            d.pop(provider, None)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(d, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def delete(self, provider):
        if self.has(provider):
            self.set(provider, "")

    @staticmethod
    def hint(key):
        return ("…" + key[-4:]) if key and len(key) > 8 else ""


def _headers(provider, key):
    if provider == "anthropic":
        return {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION, "content-type": "application/json"}
    return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def _open(req, timeout):
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(body).get("error", {})
            msg = msg.get("message") if isinstance(msg, dict) else str(msg)
        except ValueError:
            msg = body[:200]
        if e.code in (401, 403):
            raise CloudError("The key was not accepted. " + (msg or "")) from None
        if e.code == 429:
            raise CloudError("The provider says the account is over its limit or out of credit. " + (msg or "")) from None
        raise CloudError(f"The provider said {e.code}: {(msg or '')[:200]}") from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
        raise CloudOffline(str(getattr(e, "reason", e))) from None


def list_models(provider, key, timeout=15):
    """Check the key and return the chat models it can use, newest first where the provider says."""
    p = PROVIDERS[provider]
    req = urllib.request.Request(p["models_url"], headers=_headers(provider, key))
    with _open(req, timeout) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    rows = data.get("data") or []
    if provider == "anthropic":
        return [{"id": m["id"], "name": m.get("display_name") or m["id"]} for m in rows if m.get("id")]
    ids = [m["id"] for m in sorted((m for m in rows if m.get("id")), key=lambda m: -(m.get("created") or 0))]
    ids = [i for i in ids if i.startswith(("gpt-", "o1", "o3", "o4", "chatgpt")) and not any(s in i for s in _OPENAI_SKIP)]
    return [{"id": i, "name": i} for i in ids]


# ------------------------------------------------------------ streaming
def _sse(resp, cancelled):
    for raw in resp:
        if cancelled():
            return
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            return
        try:
            yield json.loads(data)
        except ValueError:
            continue


def stream(provider, key, model, messages, tools, max_tokens, on_text, cancelled, timeout=300):
    """Stream one reply. Returns (text, tool_calls in OpenAI format, output tokens)."""
    if provider == "anthropic":
        return _stream_anthropic(key, model, messages, tools, max_tokens, on_text, cancelled, timeout)
    return _stream_openai(key, model, messages, tools, max_tokens, on_text, cancelled, timeout)


def _stream_openai(key, model, messages, tools, max_tokens, on_text, cancelled, timeout):
    body = {"model": model, "messages": messages, "stream": True, "max_completion_tokens": max_tokens,
            "stream_options": {"include_usage": True}}
    if tools:
        body["tools"] = tools
    req = urllib.request.Request(PROVIDERS["openai"]["chat_url"], data=json.dumps(body).encode(),
                                 headers=_headers("openai", key), method="POST")
    text, calls, ntok = "", {}, 0
    with _open(req, timeout) as resp:
        for ev in _sse(resp, cancelled):
            for ch in ev.get("choices") or []:
                d = ch.get("delta") or {}
                if d.get("content"):
                    text += d["content"]
                    on_text(d["content"])
                for tc in d.get("tool_calls") or []:
                    i = tc.get("index", 0)
                    c = calls.setdefault(i, {"id": tc.get("id") or f"call{i}", "type": "function",
                                             "function": {"name": "", "arguments": ""}})
                    f = tc.get("function") or {}
                    c["function"]["name"] += f.get("name") or ""
                    c["function"]["arguments"] += f.get("arguments") or ""
            if ev.get("usage"):
                ntok = ev["usage"].get("completion_tokens", ntok)
    return text, [calls[k] for k in sorted(calls)], ntok


def to_anthropic(messages, tools):
    """OpenAI chat messages and tools -> Anthropic system, messages and tools."""
    system, out = [], []

    def add(role, blocks):
        if out and out[-1]["role"] == role:
            out[-1]["content"].extend(blocks)
        else:
            out.append({"role": role, "content": list(blocks)})

    for m in messages:
        role, content = m.get("role"), m.get("content") or ""
        if role == "system":
            system.append(content)
        elif role == "user":
            add("user", [{"type": "text", "text": content or " "}])
        elif role == "assistant":
            blocks = [{"type": "text", "text": content}] if content.strip() else []
            for c in m.get("tool_calls") or []:
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                except ValueError:
                    args = {}
                blocks.append({"type": "tool_use", "id": c.get("id") or "call", "name": c["function"]["name"],
                               "input": args if isinstance(args, dict) else {"value": args}})
            if blocks:
                add("assistant", blocks)
        elif role == "tool":
            add("user", [{"type": "tool_result", "tool_use_id": m.get("tool_call_id") or "call",
                          "content": content or "(no output)"}])
    atools = [{"name": t["function"]["name"], "description": t["function"].get("description", ""),
               "input_schema": t["function"].get("parameters") or {"type": "object", "properties": {}}}
              for t in (tools or []) if t.get("type") == "function"]
    return "\n\n".join(system), out, atools


def _stream_anthropic(key, model, messages, tools, max_tokens, on_text, cancelled, timeout):
    system, msgs, atools = to_anthropic(messages, tools)
    body = {"model": model, "max_tokens": max_tokens, "messages": msgs, "stream": True}
    if system:
        body["system"] = system
    if atools:
        body["tools"] = atools
    req = urllib.request.Request(PROVIDERS["anthropic"]["chat_url"], data=json.dumps(body).encode(),
                                 headers=_headers("anthropic", key), method="POST")
    text, blocks, ntok = "", {}, 0
    with _open(req, timeout) as resp:
        for ev in _sse(resp, cancelled):
            t = ev.get("type")
            if t == "content_block_start":
                b = ev.get("content_block") or {}
                if b.get("type") == "tool_use":
                    blocks[ev.get("index", 0)] = {"id": b.get("id"), "name": b.get("name"), "json": ""}
            elif t == "content_block_delta":
                d = ev.get("delta") or {}
                if d.get("type") == "text_delta" and d.get("text"):
                    text += d["text"]
                    on_text(d["text"])
                elif d.get("type") == "input_json_delta":
                    b = blocks.get(ev.get("index", 0))
                    if b is not None:
                        b["json"] += d.get("partial_json") or ""
            elif t == "message_delta":
                ntok = (ev.get("usage") or {}).get("output_tokens", ntok)
            elif t == "error":
                raise CloudError((ev.get("error") or {}).get("message", "The provider stopped the reply."))
    calls = [{"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": b["json"] or "{}"}}
             for _i, b in sorted(blocks.items())]
    return text, calls, ntok
