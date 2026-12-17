#!/usr/bin/env python3
"""aios-bench hook (v0.8.2, A8): the tool-call format check (tests/model-eval/toolformat.py) on the loaded model.

One ask per kind of ask, each with the tools Svareon sends for that kind; a pass is a proper OpenAI-style tool call
(llama-server --jinja) and a plain-text answer after the tool result. On the build machine's stand-in model the
check is skipped, as its answers say nothing about the real model's format.

Licensed under the Apache License, Version 2.0.
"""
import bench_hook as bh            # aios-bench puts tests/model-eval on PYTHONPATH
import toolformat

MID, TITLE = "toolcall_format", "Tool calls come back in the right format (one ask per kind)"

if not bh.model_url():
    bh.emit([bh.skip(MID, "no model is loaded")])
elif bh.standin():
    bh.emit([bh.skip(MID, "the stand-in model can't show the real model's tool-call format; run this on the device")])
else:
    res = toolformat.run(bh.model_url())
    bad = [f"{r['id']}: {r['why']}" for r in res if not r["ok"]]
    picks = sum(r["good_pick"] for r in res)
    bh.emit([bh.measure(MID, sum(r["ok"] for r in res), total=len(res), title=TITLE, better="higher",
                        detail=("; ".join(bad)[:400] if bad else "every call well formed")
                        + f"; a likely first tool in {picks}/{len(res)}",
                        parts={r["id"]: r["ok"] for r in res})])
