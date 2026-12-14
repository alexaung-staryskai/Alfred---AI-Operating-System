#!/usr/bin/env python3
"""The AI's own browser: a page reader that is kept apart from your Firefox.

It fetches one public web page and turns it into plain text for the model. aiosd runs
it inside the sandbox with network on but with an empty home folder, so it has no
cookies, no saved logins and no access to your Firefox profile or files. It runs no
JavaScript and fills in no forms. It refuses local and private network addresses, so a
page cannot point it at this computer's own services.

Usage:
  reader.py URL                        -> JSON {url, title, text, links} or {error}
  reader.py --search QUERY [ENGINE]    -> JSON {query, engine, results: [{title, url, snippet}]} or {error}
                                          ENGINE is "duckduckgo" (default) or the address of a SearXNG server
  reader.py --weather PLACE [DAYS]     -> JSON {place, current, daily, source} or {error}
                                          (Open-Meteo, free, no key; data CC BY 4.0)
  reader.py --feed URL                 -> JSON {url, title, items: [{title, link, summary, published}]} or {error}
                                          (an RSS or Atom news feed, parsed by feeds.py; DOCTYPE and entities refused)
A failed search also says what kind of failure it was ("kind": blocked, quota, key, network or other), so aiosd can
try the next search service and stop searching after the first block.
Search and weather also go through this reader, so they get the same sandbox, the
same private-address guard and no cookies.

Licensed under the Apache License, Version 2.0.
"""
import http.client
import ipaddress
import json
import socket
import ssl
import sys
import urllib.parse
from html.parser import HTMLParser

MAX_BYTES = 2_000_000
MAX_TEXT = 12000
UA = "Mozilla/5.0 (X11; Linux x86_64) AgentOS-Reader/0.3"
TEST_BASE = None   # set only by aiosd's own tests (--test-base), never by the model
SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "head", "form", "button", "select", "nav", "footer"}
BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "header",
         "pre", "blockquote", "table", "ul", "ol", "dd", "dt"}


VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Extract(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.skip, self.title, self.in_title = base, 0, "", False
        self.parts, self.links, self.href, self.atext = [], [], None, []
        self.hid, self.hid_depth, self.hidden = None, 0, 0

    @staticmethod
    def _hidden(attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        st = a.get("style", "").lower().replace(" ", "")
        return ("hidden" in a or a.get("aria-hidden") == "true" or "display:none" in st or "visibility:hidden" in st
                or "font-size:0" in st or "opacity:0;" in st + ";" or "height:0" in st and "overflow:hidden" in st)

    def handle_starttag(self, tag, attrs):
        # Text a reader can't see (hidden blocks, zero-size text) is left out: it is a common place to hide orders for an AI.
        if self.hid:
            if tag == self.hid:
                self.hid_depth += 1
            return
        if tag not in VOID and tag not in ("html", "body", "head") and self._hidden(attrs):
            self.hid, self.hid_depth = tag, 1
            self.hidden += 1
            return
        if tag == "title":
            self.in_title = True
        if tag in SKIP:
            self.skip += 1
        if tag in BLOCK:
            self.parts.append("\n")
        if tag in ("h1", "h2", "h3"):
            self.parts.append("## ")
        if tag == "li":
            self.parts.append("- ")
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if href.startswith(("http://", "https://", "/")):
                self.href, self.atext = urllib.parse.urljoin(self.base, href), []

    def handle_endtag(self, tag):
        if self.hid:
            if tag == self.hid:
                self.hid_depth -= 1
                if self.hid_depth <= 0:
                    self.hid = None
            return
        if tag == "title":
            self.in_title = False
        if tag in SKIP and self.skip:
            self.skip -= 1
        if tag in BLOCK:
            self.parts.append("\n")
        if tag == "a" and self.href:
            t = " ".join("".join(self.atext).split())
            if t and len(self.links) < 40:
                self.links.append({"text": t[:80], "url": self.href})
            self.href = None

    def handle_data(self, data):
        if self.hid:
            return
        if self.in_title:
            self.title += data
            return
        if self.skip:
            return
        self.parts.append(data)
        if self.href is not None:
            self.atext.append(data)

    def text(self):
        lines = [" ".join(l.split()) for l in "".join(self.parts).splitlines()]
        out, blank = [], 0
        for l in lines:
            if not l or l in ("-", "##"):
                blank += 1
                continue
            if blank and out:
                out.append("")
            out.append(l)
            blank = 0
        return "\n".join(out)


def public_ip(host):
    """Resolve host and return one address that is on the public internet, else raise."""
    infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    for fam, _, _, _, addr in infos:
        ip = ipaddress.ip_address(addr[0])
        if not ip.is_global or ip.is_multicast:
            raise ValueError(f"{host} points to a local or private address, so it was not opened.")
    return infos[0][4][0]


class Pinned(http.client.HTTPSConnection):
    def __init__(self, host, ip, **kw):
        super().__init__(host, **kw)
        self._ip = ip

    def connect(self):
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class PinnedPlain(http.client.HTTPConnection):
    def __init__(self, host, ip, **kw):
        super().__init__(host, **kw)
        self._ip = ip

    def connect(self):
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


def fetch(url, want="page"):
    """want: "page" (HTML or text turned into text), "html" (raw HTML), "json" (parsed JSON)."""
    if TEST_BASE and want != "page":
        t = urllib.parse.urlsplit(url)
        url = TEST_BASE.rstrip("/") + t.path + ("?" + t.query if t.query else "")
    for _hop in range(6):
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ValueError("Only http and https pages can be read.")
        ip = u.hostname if (TEST_BASE and want != "page") else public_ip(u.hostname)
        port = u.port or (443 if u.scheme == "https" else 80)
        if u.scheme == "https":
            conn = Pinned(u.hostname, ip, port=port, timeout=20, context=ssl.create_default_context())
        else:
            conn = PinnedPlain(u.hostname, ip, port=port, timeout=20)
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        accept = {"json": "application/json", "feed": "application/rss+xml,application/atom+xml,application/xml,text/xml;q=0.9"
                  }.get(want, "text/html,text/plain;q=0.9")
        conn.request("GET", path, headers={"User-Agent": UA, "Accept": accept,
                                           "Accept-Language": "en", "Host": u.netloc})
        r = conn.getresponse()
        if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
            url = urllib.parse.urljoin(url, r.getheader("Location"))
            conn.close()
            continue
        if r.status >= 400:
            raise SearchError(f"The site answered {r.status}.", "blocked" if r.status in (403, 429) else "other")
        ctype = (r.getheader("Content-Type") or "").lower()
        if want == "feed":
            raw = r.read(MAX_BYTES + 1)
            conn.close()
            if len(raw) > MAX_BYTES:
                raise ValueError("The feed is too big to read.")
            head = raw[:400].lstrip().lower()
            if not (any(t in ctype for t in ("xml", "rss", "atom")) or head.startswith((b"<?xml", b"<rss", b"<feed", b"<rdf"))):
                raise ValueError(f"That address is not a news feed ({ctype or 'unknown type'}).")
            import feeds
            return dict(feeds.parse(raw), url=url)
        if want == "json":
            if "json" not in ctype:
                raise ValueError(f"The service did not send data ({ctype or 'unknown type'}).")
            raw = r.read(MAX_BYTES)
            conn.close()
            return json.loads(raw.decode("utf-8", "replace"))
        if not any(t in ctype for t in ("text/html", "text/plain", "application/xhtml")):
            raise ValueError(f"That link is not a web page ({ctype or 'unknown type'}).")
        raw = r.read(MAX_BYTES)
        conn.close()
        charset = "utf-8"
        if "charset=" in ctype:
            charset = ctype.split("charset=")[1].split(";")[0].strip() or "utf-8"
        html = raw.decode(charset, "replace")
        if want == "html":
            return {"url": url, "html": html, "status": r.status}
        if "text/plain" in ctype:
            return {"url": url, "title": "", "text": html[:MAX_TEXT], "links": []}
        # The same hidden-text rules as everything else the AI reads (guard.py): off-screen, transparent, sr-only, ...
        removed = 0
        try:
            import os as _os
            sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
            import guard
            before = len(html)
            html = guard.strip_hidden_html(html)
            removed = 1 if len(html) < before - 40 else 0
        except Exception:  # noqa: BLE001  - the reader's own check below still runs
            pass
        p = Extract(url)
        p.feed(html)
        text = p.text()
        cut = len(text) > MAX_TEXT
        return {"url": url, "title": " ".join(p.title.split())[:200], "hidden": p.hidden + removed,
                "text": text[:MAX_TEXT] + ("\n[... page cut here ...]" if cut else ""), "links": p.links}
    raise ValueError("Too many redirects.")


# ---------------------------------------------------------------- web search
class SearchError(ValueError):
    """A search that gave nothing, with what kind of failure it was: blocked (a person check), quota, key, network."""

    def __init__(self, words, kind="other"):
        super().__init__(words)
        self.kind = kind


class DDGResults(HTMLParser):
    """Results from DuckDuckGo's plain HTML page (no JavaScript, no key)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results, self.cur, self.field = [], None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "a" and "result__a" in cls:
            self.cur = {"title": "", "url": ddg_target(a.get("href") or ""), "snippet": ""}
            self.results.append(self.cur)
            self.field = "title"
        elif "result__snippet" in cls and self.cur is not None:
            self.field = "snippet"

    def handle_endtag(self, tag):
        if tag in ("a", "div", "td"):
            self.field = None

    def handle_data(self, data):
        if self.cur is not None and self.field:
            self.cur[self.field] += data


def ddg_target(href):
    """DuckDuckGo wraps each result as //duckduckgo.com/l/?uddg=<real address>."""
    u = urllib.parse.urlsplit(urllib.parse.urljoin("https://duckduckgo.com/", href))
    q = urllib.parse.parse_qs(u.query)
    return q["uddg"][0] if "uddg" in q else urllib.parse.urlunsplit(u)


def clean(results, n=8):
    out = []
    for r in results:
        url = (r.get("url") or "").strip()
        if not url.startswith(("http://", "https://")) or "duckduckgo.com/y.js" in url:
            continue  # ads and tracking links
        out.append({"title": " ".join((r.get("title") or "").split())[:160] or url,
                    "url": url, "snippet": " ".join((r.get("snippet") or "").split())[:300]})
        if len(out) >= n:
            break
    return out


def search(query, engine="duckduckgo"):
    query = " ".join(query.split())[:300]
    if not query:
        raise ValueError("Nothing to search for.")
    if engine in ("", "duckduckgo"):
        page = fetch("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query}), want="html")
        p = DDGResults()
        p.feed(page["html"])
        res = clean(p.results)
        if not res:
            low = page["html"].lower()
            if "anomaly" in low or "captcha" in low or page.get("status") == 202:
                raise SearchError("DuckDuckGo asked to check that a person is searching, so it gave no results.",
                                  "blocked")
            if "no results" in low or "no-results" in low:
                return {"query": query, "engine": "DuckDuckGo", "results": []}
            raise ValueError("DuckDuckGo's page did not look as expected, so no results were read.")
        return {"query": query, "engine": "DuckDuckGo", "results": res}
    e = urllib.parse.urlsplit(engine)
    if e.scheme not in ("http", "https") or not e.hostname:
        raise ValueError("The search service should be duckduckgo or the https address of a SearXNG server.")
    data = fetch(engine.rstrip("/") + "/search?" + urllib.parse.urlencode({"q": query, "format": "json"}), want="json")
    res = clean({"title": r.get("title"), "url": r.get("url"), "snippet": r.get("content")} for r in data.get("results", []))
    return {"query": query, "engine": f"SearXNG at {e.hostname}", "results": res}


# ---------------------------------------------------------------- weather
WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
       61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers",
       82: "violent showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm",
       96: "thunderstorm with hail", 99: "thunderstorm with heavy hail"}


def weather(place, days=1):
    place = " ".join(place.split())[:100]
    if not place:
        raise ValueError("Which place? Give a city or town.")
    days = max(1, min(int(days or 1), 7))
    geo = fetch("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": place.split(",")[0].strip(), "count": 5, "language": "en", "format": "json"}), want="json")
    hits = geo.get("results") or []
    if "," in place and hits:   # "Paris, Texas": prefer the hit whose country or region matches
        want = place.split(",", 1)[1].strip().lower()
        hits = sorted(hits, key=lambda h: want not in f"{h.get('country', '')} {h.get('admin1', '')} {h.get('country_code', '')}".lower())
    if not hits:
        raise ValueError(f"No place called {place} was found.")
    g = hits[0]
    fc = fetch("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": g["latitude"], "longitude": g["longitude"], "timezone": "auto", "forecast_days": days,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum"}),
        want="json")
    cu, cun = fc.get("current", {}), fc.get("current_units", {})
    d = fc.get("daily", {})
    daily = []
    for i, day in enumerate(d.get("time", [])[:days]):
        pick = lambda k: (d.get(k) or [None] * (i + 1))[i]  # noqa: E731
        daily.append({"date": day, "sky": WMO.get(pick("weather_code"), "unknown"), "max_c": pick("temperature_2m_max"),
                      "min_c": pick("temperature_2m_min"), "rain_chance_pct": pick("precipitation_probability_max"),
                      "rain_mm": pick("precipitation_sum")})
    parts = []
    for x in (g.get("name"), g.get("admin1"), g.get("country")):
        if x and x not in parts:
            parts.append(x)
    return {"place": ", ".join(parts),
            "timezone": fc.get("timezone", g.get("timezone", "")),
            "current": {"time": cu.get("time"), "sky": WMO.get(cu.get("weather_code"), "unknown"),
                        "temp_c": cu.get("temperature_2m"), "feels_like_c": cu.get("apparent_temperature"),
                        "humidity_pct": cu.get("relative_humidity_2m"), "rain_mm": cu.get("precipitation"),
                        "wind": f"{cu.get('wind_speed_10m')} {cun.get('wind_speed_10m', 'km/h')}"},
            "daily": daily, "source": "Open-Meteo (open-meteo.com), weather data CC BY 4.0"}


def _kind(e):
    if isinstance(e, SearchError):
        return e.kind
    if isinstance(e, (OSError, http.client.HTTPException)):
        return "network"
    return "other"


def main():
    global TEST_BASE
    sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
    argv = sys.argv[1:]
    if len(argv) >= 2 and argv[0] == "--test-base":
        TEST_BASE, argv = argv[1], argv[2:]
    try:
        if argv and argv[0] == "--search" and len(argv) in (2, 3):
            print(json.dumps(search(argv[1], argv[2] if len(argv) == 3 else "duckduckgo")))
        elif argv and argv[0] == "--feed" and len(argv) == 2:
            print(json.dumps(fetch(argv[1], want="feed")))
        elif argv and argv[0] == "--weather" and len(argv) in (2, 3):
            print(json.dumps(weather(argv[1], argv[2] if len(argv) == 3 else 1)))
        elif len(argv) == 1:
            print(json.dumps(fetch(argv[0])))
        else:
            print(json.dumps({"error": "usage: reader.py URL | --search QUERY [ENGINE] | --weather PLACE [DAYS] | --feed URL"}))
            return 2
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"error": str(e), "kind": _kind(e)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
