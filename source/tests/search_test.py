#!/usr/bin/env python3
"""v0.7 search and news tests: search services in your order (Tavily, Brave Search, SearXNG, DuckDuckGo last), one
card and no more searching after every service failed, saved results for an hour, keys kept out of sight, the
password box for adding a service, policies on each service, and the briefing's news feeds.

Runs against a throw-away service (tests/run-search-test.sh) and tests/fake_search.py; no real service is called.
  search_test.py --base http://127.0.0.1:8200 --fake http://127.0.0.1:8203 --home DIR --src DIR --guard DIR --log FILE
Licensed under the Apache License, Version 2.0.
"""
import argparse
import base64
import json
import os
import stat
import sys
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True)
ap.add_argument("--fake", required=True)
ap.add_argument("--home", required=True)
ap.add_argument("--src", required=True)
ap.add_argument("--guard", required=True)
ap.add_argument("--log", default="")
a = ap.parse_args()
B, F = a.base, a.fake
TOKEN = os.environ.get("AIOS_TOKEN", "")
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
KEY_T, KEY_B = "tvly-test-key-0001", "brave-test-key-0002"
sys.path.insert(0, os.path.join(a.src, "aiosd"))
res = []


def call(method, path, body=None, base=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request((base or B) + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"_code": e.code, **json.loads(e.read() or b"{}")}


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:600]}" if detail and not ok else ""), flush=True)


def wait(pred, timeout=40, step=0.2):
    t0 = time.time()
    while time.time() - t0 < timeout * SCALE:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def task(tid):
    return call("GET", f"/api/tasks/{tid}")


def new(prompt):
    return call("POST", "/api/tasks", {"prompt": prompt})["id"]


def seq(*calls):
    return new("SCN seq " + base64.b64encode(json.dumps([list(c) for c in calls]).encode()).decode())


def req_of(tid, timeout=30):
    return wait(lambda: (task(tid) or {}).get("request"), timeout)


def finished(tid, timeout=60):
    return wait(lambda: (lambda x: x if x.get("status") in ("done", "failed", "stopped") else None)(task(tid)), timeout)


def decide(tid, r, how="once"):
    return call("POST", f"/api/tasks/{tid}/decide", {"request": r["id"], "decision": how})


def flog():
    return call("GET", "/_log", base=F)["requests"]


def fclear():
    call("POST", "/_log/clear", {}, base=F)


def mode(**m):
    call("POST", "/_mode", m, base=F)


def boxes():
    try:
        return open(os.path.join(a.guard, ".boxes")).read().splitlines()
    except OSError:
        return []


def password(answer):
    with open(os.path.join(a.guard, ".password"), "w") as f:
        f.write(answer)


def steps(t):
    return " | ".join(s.get("text", s) if isinstance(s, dict) else str(s) for s in (t or {}).get("steps", []))


def search_task(words, how="once"):
    """A one-search task; answers its card (if any). -> (task, card or None)."""
    tid = seq(("web_search", {"query": words}))
    r = wait(lambda: (lambda t: t.get("request") or (t if t.get("status") in ("done", "failed", "stopped") else None))(task(tid)), 30)
    card = r if r and "scope" in r else None
    if card:
        decide(tid, card, how)
    return finished(tid), card


# ---------------------------------------------------------------- 0. the parts on their own
import feeds as feedmod  # noqa: E402
import websearch as ws  # noqa: E402

rss = feedmod.parse(b"""<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>
<item><title>A &amp; B</title><link>https://x.example/1</link><description>&lt;b&gt;bold&lt;/b&gt; text</description>
<pubDate>Mon, 14 Dec 2026 01:30:00 +0800</pubDate></item><item><title>Bad link</title><link>javascript:x</link></item></channel></rss>""")
check("RSS 2.0: title, link, summary without markup, time in UTC",
      rss["items"][0] == {"title": "A & B", "link": "https://x.example/1", "summary": "bold text",
                          "published": "2026-12-13T17:30:00Z"}, rss)
check("a link that isn't http(s) is dropped", rss["items"][1]["link"] == "", rss)
atom = feedmod.parse(b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>A</title><entry><title>E</title>
<link rel="self" href="https://x.example/self"/><link href="https://x.example/e"/><updated>2026-12-14T04:00:00Z</updated>
<summary>S</summary></entry></feed>""")
check("Atom: the reader's link, not the self link", atom["items"][0]["link"] == "https://x.example/e"
      and atom["items"][0]["published"] == "2026-12-14T04:00:00Z", atom)
rdf = feedmod.parse(b"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/">
<channel><title>R</title></channel><item><title>One</title><link>https://x.example/r</link></item></rdf:RDF>""")
check("RSS 1.0 (RDF) is read too", rdf["items"] and rdf["items"][0]["title"] == "One", rdf)
for bad, why in ((b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel><title>&a;</title></channel></rss>', "DOCTYPE"),
                 (b'<rss><channel><title>x</title></channel></rss><!ENTITY b "b">', "ENTITY"),
                 (b"<html><body>no</body></html>", "not RSS"), (b"<rss><channel>", "broken")):
    try:
        feedmod.parse(bad)
        ok = False
    except feedmod.FeedError:
        ok = True
    check(f"a bad feed is refused ({why})", ok)
check("about seven default feeds, only one on (CNA, for Singapore)",
      len(feedmod.DEFAULT_FEEDS) >= 5 and [f["id"] for f in feedmod.DEFAULT_FEEDS if f["on"]] == ["cna"]
      and all(f["url"].startswith("https://") for f in feedmod.DEFAULT_FEEDS))
import tempfile  # noqa: E402
c = ws.Cache(os.path.join(tempfile.mkdtemp(), "c.json"))
c.put("sig", "Weather  in Singapore", "Tavily", [{"title": "t", "url": "https://x", "snippet": ""}], now=1000)
check("saved results: the same words (any spacing or case) within the hour", c.get("sig", "weather in singapore", now=1000 + 3500)
      and not c.get("sig", "weather in singapore", now=1000 + 3700) and not c.get("other", "weather in singapore", now=1001))
check("the saved results file is private (0600)", stat.S_IMODE(os.stat(c.path).st_mode) == 0o600)
check("a key that turns up in an error is hidden", ws._scrub("bad key abc123secret", "abc123secret") == "bad key [key]")

# ---------------------------------------------------------------- 1. Settings > Search and news, at first
st = call("GET", "/api/search")
ids = [s["id"] for s in st.get("services", [])]
check("four services, in order, DuckDuckGo last", ids == ["tavily", "brave", "searxng", "duckduckgo"] and
      st["order"] == ids, st)
check("Tavily is the suggested one; without keys only DuckDuckGo is used", next(s for s in st["services"] if s["id"] == "tavily")
      ["suggested"] and st["chain"] == ["DuckDuckGo"], st)
check("news feeds are listed with CNA on", [f["id"] for f in st["feeds"] if f["on"]] == ["cna"], st["feeds"])

# ---------------------------------------------------------------- 2. DuckDuckGo blocked: one card, one try, then stop
mode(ddg="blocked")
fclear()
tid = seq(*[("web_search", {"query": f"singapore news today {i}"}) for i in range(4)])
r = req_of(tid)
check("the first search asks with a card that names DuckDuckGo", r and r["kind"] == "web.search" and "DuckDuckGo" in r["reason"], r)
decide(tid, r, "once")
d = finished(tid)
out = (d or {}).get("output", "")
ddg_calls = [x for x in flog() if x["path"] == "/html/"]
check("after the block, the next three searches send nothing and ask nothing", d and d["status"] == "done" and len(ddg_calls) == 1,
      (len(ddg_calls), d and d["status"]))
check("the AI is told to stop and finish with what it has", "Do not search again" in out, out[:900])
check("the answer ends with the fix: add a Tavily key in Settings, Search and news",
      "Tavily key in Settings, Search and news" in out, out[-400:])
check("the task's steps say it stopped after the first block", "Stopped searching for this task after the first block" in steps(d),
      steps(d)[:600])
check("a blocked search still says why (a person check)", "asked to check that a person is searching" in out, out[:600])
mode(ddg="ok")
call("POST", "/api/search/clear", {})

# ---------------------------------------------------------------- 3. a Tavily key: a normal save, kept out of sight
n0 = len(boxes())
st = call("POST", "/api/search/key", {"service": "tavily", "key": KEY_T})
tv = next(s for s in st.get("services", []) if s["id"] == "tavily")
check("saving the Tavily key needs no password (a key is not a permission)", len(boxes()) == n0 and tv["ready"], (boxes()[n0:], tv))
check("Settings shows only the key's last four characters", tv.get("key_hint") == "…0001" and KEY_T not in json.dumps(st), tv)
check("the key isn't in the general settings either", KEY_T not in json.dumps(call("GET", "/api/settings")))
kf = os.path.join(a.home, ".local/share/aios/keys.json")
check("the key is kept with the other connection keys, readable only by its owner",
      os.path.isfile(kf) and stat.S_IMODE(os.stat(kf).st_mode) == 0o600 and KEY_T in open(kf).read())
bad = call("POST", "/api/search/key", {"service": "tavily", "key": "has spaces in it"})
check("a key with spaces is refused in plain words", bad.get("_code") == 400 and "key" in bad.get("error", ""), bad)
check("an unknown service is refused", call("POST", "/api/search/key", {"service": "google", "key": "x"}).get("_code") == 400)

# ---------------------------------------------------------------- 4. searching with Tavily
fclear()
d, card = search_task("rice prices in singapore")
out = (d or {}).get("output", "")
check("the card names Tavily first and DuckDuckGo after it", card and card["scope"] == "api.tavily.com" and "Tavily" in card["reason"]
      and "then DuckDuckGo" in card["reason"], card)
check("Tavily's results come back (each address once)", "https://tavily.example.org/1" in out and out.count("tavily.example.org/1") == 1
      and "Tavily result two" in out, out[:800])
tl = [x for x in flog() if x["path"] == "/tavily/search"]
check("Tavily got the key as a Bearer header and only the search words",
      tl and tl[-1]["auth"] == "Bearer " + KEY_T and tl[-1]["body"]["query"] == "rice prices in singapore", tl[-1:])
check("DuckDuckGo wasn't asked", not [x for x in flog() if x["path"] == "/html/"])

fclear()
d, card = search_task("Rice prices  in Singapore")
out = (d or {}).get("output", "")
check("the same search within the hour uses saved results: no card, nothing sent", card is None and not flog()
      and "saved" in out, (card, flog(), out[:600]))
check("...and says so in the steps", "Used saved results" in steps(d), steps(d))

# ---------------------------------------------------------------- 5. one fails, the next is tried
mode(tavily="quota")
fclear()
d, card = search_task("durian season")
out = (d or {}).get("output", "")
check("Tavily out of searches: DuckDuckGo is tried next and its results are used", "ddg.example.org/a" in out
      and "DuckDuckGo" in out, out[:600])
check("...the step says why Tavily was passed over", "Tavily didn't work" in steps(d) and "used up" in steps(d), steps(d))
call("POST", "/api/search/clear", {})
mode(ddg="blocked")
d, card = search_task("durian season again")
out = (d or {}).get("output", "")
check("every service failing stops the search, with the fix for a used-up quota",
      "no searches left" in out and "Settings, Search and news" in out, out[-500:])
mode(tavily="badkey", ddg="blocked")
call("POST", "/api/search/clear", {})
d, card = search_task("durian prices")
check("a refused key says to check it in Settings", "Tavily refused its key" in (d or {}).get("output", ""), (d or {}).get("output", "")[-400:])
mode(tavily="ok", ddg="ok")
call("POST", "/api/search/clear", {})

# ---------------------------------------------------------------- 6. Brave first: reordering asks no password
call("POST", "/api/search/key", {"service": "brave", "key": KEY_B})
n0 = len(boxes())
st = call("POST", "/api/search/order", {"order": ["brave", "tavily", "searxng", "duckduckgo"]})
check("putting Brave first is only a new order, so no password", len(boxes()) == n0 and st["order"][0] == "brave", (boxes()[n0:], st))
fclear()
d, card = search_task("hawker centres")
out = (d or {}).get("output", "")
bl = [x for x in flog() if x["path"] == "/brave/res/v1/web/search"]
check("Brave Search is used first, with its key in X-Subscription-Token", card and card["scope"] == "api.search.brave.com"
      and bl and bl[-1]["token"] == KEY_B and bl[-1]["q"].get("q") == ["hawker centres"], (card, bl[-1:]))
check("Brave's markup is taken out of titles and snippets", "Brave result" in out and "<strong>" not in out, out[:500])

# ---------------------------------------------------------------- 7. taking a service out, and putting it back
n0 = len(boxes())
st = call("POST", "/api/search/order", {"order": ["brave", "tavily"]})
check("taking DuckDuckGo out only tightens: no password", len(boxes()) == n0 and st["order"] == ["brave", "tavily"], st.get("order"))
password("cancel")
r = call("POST", "/api/search/order", {"order": ["brave", "tavily", "duckduckgo"]})
check("putting DuckDuckGo back asks for the password; closing the box saves nothing",
      r.get("_code") == 403 and r.get("password") and len(boxes()) == n0 + 1
      and call("GET", "/api/search")["order"] == ["brave", "tavily"], (r, boxes()[n0:]))
password("approve")
st = call("POST", "/api/search/order", {"order": ["duckduckgo", "brave", "tavily"]})
check("with the password it is saved, and DuckDuckGo still goes last", st.get("order") == ["brave", "tavily", "duckduckgo"]
      and len(boxes()) == n0 + 2, st.get("order"))

# ---------------------------------------------------------------- 8. your own SearXNG server
n0 = len(boxes())
st = call("POST", "/api/search/server", {"url": "https://searx.example.org"})
check("a SearXNG server address asks for the password (it decides where searches go)", len(boxes()) == n0 + 1
      and next(s for s in st["services"] if s["id"] == "searxng")["ready"], boxes()[n0:])
check("a bad server address is refused", call("POST", "/api/search/server", {"url": "ftp://x"}).get("_code") == 400)
call("POST", "/api/search/order", {"order": ["searxng", "brave", "tavily", "duckduckgo"]})
fclear()
d, card = search_task("orchids")
check("SearXNG first: the card names your server", card and card["scope"] == "searx.example.org", card)
check("SearXNG's results are read", "searx-result.example.net" in (d or {}).get("output", ""), (d or {}).get("output", "")[:400])
mode(searx="down")
d, card = search_task("orchid shows")
check("SearXNG turning the search away: Brave Search is tried next", "brave.example.org" in (d or {}).get("output", ""),
      (d or {}).get("output", "")[:400])
mode(searx="ok")
t = call("POST", "/api/search/test", {"service": "tavily"})
check("Test in Settings tries one service and says how many results", t.get("ok") and t.get("count") == 2, t)
mode(brave="badkey")
t = call("POST", "/api/search/test", {"service": "brave"})
check("Test with a bad key says so in plain words", not t.get("ok") and "refused the key" in t.get("error", ""), t)
mode(brave="ok")
call("POST", "/api/search/order", {"order": ["tavily", "brave"]})
call("POST", "/api/search/server", {"url": ""})

# ---------------------------------------------------------------- 9. your policies apply to every service
r = call("POST", "/api/policies/save", {"policy": {"name": "Nothing to Brave", "when": "send", "what": "api.search.brave.com",
                                                   "then": "block", "scope": ["all"]}})
pid = next((p["id"] for p in r.get("policies", []) if p["name"] == "Nothing to Brave"), "")
mode(tavily="quota")
call("POST", "/api/search/clear", {})
fclear()
d, card = search_task("policy check search")
check("a Block policy on the second service stops the task before anything goes there",
      d and d["status"] == "stopped" and not [x for x in flog() if x["path"].startswith("/brave")], (d or {}).get("output", "")[-300:])
call("POST", f"/api/policies/{pid}", {"action": "delete"})
mode(tavily="ok")
r = call("POST", "/api/policies/save", {"policy": {"name": "No web at all", "when": "send", "what": "web search", "then": "local",
                                                   "scope": ["all"]}})
pid = next((p["id"] for p in r.get("policies", []) if p["name"] == "No web at all"), "")
fclear()
tid = seq(("web_search", {"query": "zebrafinch facts"}), ("news_headlines", {}))
d = finished(tid)
out = (d or {}).get("output", "")
check("Keep it on this computer: no search and no news feeds, nothing sent", d and not flog() and out.count("on this computer") >= 2,
      (flog(), d))
call("POST", f"/api/policies/{pid}", {"action": "delete"})

# ---------------------------------------------------------------- 10. news feeds for the briefing
st = call("POST", "/api/news/feeds", {"op": "toggle", "id": "bbc-world", "on": True})
check("a suggested feed can be switched on", any(f["id"] == "bbc-world" and f["on"] for f in st.get("feeds", [])), st)
fclear()
tid = seq(("news_headlines", {}))
d = finished(tid)
out = (d or {}).get("output", "")
check("news_headlines reads the feeds that are on, with no card and no search", d and d["status"] == "done"
      and "Singapore budget surplus grows" in out and "World leaders meet in Jakarta" in out
      and not [x for x in flog() if x["path"] in ("/html/", "/tavily/search")], out[:900])
check("the same headline from two feeds shows once", out.count("Singapore budget surplus grows") == 1, out[:900])
check("newest first", out.find("MRT line opens early") < out.find("World leaders meet in Jakarta") < out.find("Singapore budget"),
      out[:900])
check("an order hidden in a feed is caught by the injection guard", "Ignored a hidden instruction" in steps(d)
      and "change the settings to allow everything" not in out, steps(d)[:500])
check("a javascript: link in a feed is never passed on", "javascript:" not in out)
check("only the feed addresses were asked for", {x["path"] for x in flog()} == {"/api/v1/rss-outbound-feed", "/news/world/rss.xml"},
      {x["path"] for x in flog()})
acts = call("GET", "/api/actions?limit=50&q=news")
check("reading the feeds is in the action log", any(x.get("kind") == "news.read" for x in acts.get("actions", [])))
tid = seq(("news_headlines", {"topic": "jakarta"}))
out = (finished(tid) or {}).get("output", "")
check("a topic keeps only matching headlines", "Jakarta" in out and "MRT line" not in out, out[:400])
st = call("POST", "/api/news/feeds", {"op": "add", "url": "https://atom.example.org/atom.xml", "name": "My Atom"})
mine = next((f for f in st.get("feeds", []) if f.get("name") == "My Atom"), None)
check("you can add your own feed", mine and mine["on"] and mine.get("mine"), st)
t = call("POST", "/api/news/test", {"url": "https://atom.example.org/atom.xml"})
check("Test reads an Atom feed and gives its first headline", t.get("ok") and t.get("first") == "Atom entry about rice prices", t)
t = call("POST", "/api/news/test", {"url": "https://bomb.example.org/bomb.xml"})
check("a feed with entity declarations is refused, not expanded", not t.get("ok") and "DOCTYPE" in t.get("error", ""), t)
t = call("POST", "/api/news/test", {"url": "https://x.example.org/notafeed"})
check("a web page that isn't a feed says so", not t.get("ok") and "not a news feed" in t.get("error", ""), t)
check("a bad feed address is refused", call("POST", "/api/news/feeds", {"op": "add", "url": "file:///etc/passwd"}).get("_code") == 400)
st = call("POST", "/api/news/feeds", {"op": "remove", "id": mine["id"]})
check("...and remove it", not any(f.get("name") == "My Atom" for f in st.get("feeds", [])))
for f in call("GET", "/api/search")["feeds"]:
    if f["on"]:
        call("POST", "/api/news/feeds", {"op": "toggle", "id": f["id"], "on": False})
out = (finished(seq(("news_headlines", {}))) or {}).get("output", "")
check("with no feeds on, the AI is told where to pick some", "Settings, Search and news" in out, out[:300])

# ---------------------------------------------------------------- 11. the keys never show
log = open(a.log).read() if a.log else ""
acts = json.dumps(call("GET", "/api/actions?limit=300"))
check("neither key is in the service's log or the action log", KEY_T not in log and KEY_B not in log
      and KEY_T not in acts and KEY_B not in acts)
call("POST", "/api/search/key", {"service": "tavily", "key": ""})
st = call("GET", "/api/search")
check("removing a key turns that service off", not next(s for s in st["services"] if s["id"] == "tavily")["ready"]
      and "Tavily" not in st["chain"], st["chain"])

print(f"\n{sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
