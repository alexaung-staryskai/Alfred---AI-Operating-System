"""Helpers for an aios-bench hook (an executable in tests/bench.d that prints measures as JSON).

    #!/usr/bin/env python3
    import bench_hook as bh            # aios-bench puts tests/model-eval on PYTHONPATH
    t0 = bh.now()
    answer = bh.chat("Sort this ask into one word: news, mail, site, files, system or general. Ask: ...")
    bh.emit([bh.measure("routing30_right", 28, total=30, detail="2 sorted as general"),
             bh.measure("routing30_added_s", bh.now() - t0, unit="s")])

The ids aios-bench knows (and their titles and which way is better) are listed by `aios-bench measures`; a hook
may also send new ids, with a "title" and "better" ("lower" or "higher"). Use status "skipped" with a detail when
the measure can't run here (for example the meaning half of the note test without an embedding model).

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import time
import urllib.request


def model_url():
    """The test llama-server (OpenAI-style), or '' when no model is loaded."""
    return os.environ.get("AIOS_BENCH_MODEL_URL", "")


def standin():
    """True when the model is the build machine's stand-in (scores then say nothing about the real model)."""
    return os.environ.get("AIOS_BENCH_STANDIN") == "1"


def now():
    return time.monotonic()


def chat(prompt, system="", max_tokens=200, timeout=None, **extra):
    """One answer from the loaded model, with Svareon's request settings (thinking off, temperature 0)."""
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    body = {"messages": msgs, "temperature": 0, "max_tokens": max_tokens, "stream": False,
            "chat_template_kwargs": {"enable_thinking": False}, "cache_prompt": True}
    body.update(extra)
    req = urllib.request.Request(model_url() + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t = timeout or int(os.environ.get("AIOS_BENCH_TIMEOUT", "300"))
    with urllib.request.urlopen(req, timeout=t) as r:
        out = json.loads(r.read())
    return out["choices"][0]["message"].get("content") or ""


def measure(mid, value, total=None, unit=None, detail=None, parts=None, title=None, better=None, status="ok"):
    d = {"id": mid, "value": value, "status": status}
    for k, v in (("total", total), ("unit", unit), ("detail", detail), ("parts", parts), ("title", title),
                 ("better", better)):
        if v is not None:
            d[k] = v
    return d


def skip(mid, why):
    return {"id": mid, "status": "skipped", "detail": why}


def emit(measures):
    """Print the measures as the hook's result (the last line of its output)."""
    print(json.dumps({"measures": measures}), flush=True)
