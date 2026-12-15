"""News feeds (RSS 2.0, RSS 1.0 and Atom) for the daily briefing, read with the standard library only.

The briefing reads the feeds the person picked in Settings > Search and news, so the news needs no web search, no key
and nothing that can ask "are you a person?". aiosd fetches each feed through its own reader in the sandbox
(reader.py --feed URL), which calls parse() below; the headlines then go through the injection guard like any other
outside text.

Safety of the parser: a feed is outside data. A document with a DOCTYPE (and so any entity declaration) is refused
before it is parsed, which rules out entity expansion ("billion laughs") and external entities; the size is capped by the
reader (2 MB); only text is kept, never markup, and every field is cut short.

Licensed under the Apache License, Version 2.0.
"""
import email.utils
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser

ATOM = "{http://www.w3.org/2005/Atom}"
RSS1 = "{http://purl.org/rss/1.0/}"
DC = "{http://purl.org/dc/elements/1.1/}"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}"
MAX_ITEMS = 40

# Suggestions shown in Settings > Search and news. Well-known public feeds; only the first is on by default. v0.8: each
# has a topic, so a "tech news" ask reads only the Technology feeds (the person can change a feed's topic).
DEFAULT_FEEDS = [
    {"id": "cna", "topic": "Singapore", "name": "CNA · Latest news", "kind": "News · Singapore and Asia",
     "url": "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml", "on": True},
    {"id": "bbc-world", "topic": "World", "name": "BBC News · World", "kind": "News · World",
     "url": "https://feeds.bbci.co.uk/news/world/rss.xml", "on": False},
    {"id": "bbc-asia", "topic": "Asia", "name": "BBC News · Asia", "kind": "News · Asia",
     "url": "https://feeds.bbci.co.uk/news/world/asia/rss.xml", "on": False},
    {"id": "aljazeera", "topic": "World", "name": "Al Jazeera · All news", "kind": "News · World",
     "url": "https://www.aljazeera.com/xml/rss/all.xml", "on": False},
    {"id": "guardian-world", "topic": "World", "name": "The Guardian · World", "kind": "News · World",
     "url": "https://www.theguardian.com/world/rss", "on": False},
    {"id": "npr", "topic": "United States", "name": "NPR · News", "kind": "News · United States",
     "url": "https://feeds.npr.org/1001/rss.xml", "on": False},
    {"id": "hn", "topic": "Technology", "name": "Hacker News", "kind": "Technology",
     "url": "https://news.ycombinator.com/rss", "on": False},
]


class FeedError(ValueError):
    pass


class _Text(HTMLParser):
    """The text of an HTML snippet (feeds often put HTML in the summary)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in ("p", "br", "div", "li"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def text_of(s, most=300):
    s = s or ""
    if "<" in s:
        p = _Text()
        try:
            p.feed(s)
            p.close()
            s = "".join(p.parts)
        except Exception:  # noqa: BLE001 - a broken snippet: keep the raw words without tags
            s = re.sub(r"<[^>]*>", " ", s)
    s = " ".join(s.split())
    return s if len(s) <= most else s[:most - 1].rstrip() + "…"


def _when(s):
    """An ISO time (UTC) from an RSS date (RFC 822) or an Atom date (RFC 3339); '' if it can't be read."""
    s = (s or "").strip()
    if not s:
        return ""
    try:
        d = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        d = None
    if d is None:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _t(el, tag):
    x = el.find(tag)
    return (x.text or "") if x is not None else ""


def _safe_link(u):
    u = (u or "").strip()
    return u if u.startswith(("http://", "https://")) else ""


def parse(data):
    """Bytes of a feed -> {"title", "items": [{"title", "link", "summary", "published"}]}. Raises FeedError."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    low = data[:65536].lower()
    if b"<!doctype" in low or b"<!entity" in data.lower():
        raise FeedError("The feed has a DOCTYPE or entity declarations, so it was not read.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise FeedError(f"The feed could not be read ({e}).") from None
    items, title = [], ""
    tag = root.tag
    if tag == ATOM + "feed":
        title = _t(root, ATOM + "title")
        for e in root.findall(ATOM + "entry")[:MAX_ITEMS]:
            link = ""
            for l in e.findall(ATOM + "link"):
                if l.get("rel") in (None, "", "alternate"):
                    link = l.get("href") or ""
                    break
            summ = _t(e, ATOM + "summary") or _t(e, ATOM + "content")
            items.append({"title": text_of(_t(e, ATOM + "title"), 200), "link": _safe_link(link),
                          "summary": text_of(summ), "published": _when(_t(e, ATOM + "published") or _t(e, ATOM + "updated"))})
    elif tag == "rss":
        ch = root.find("channel")
        if ch is None:
            raise FeedError("The feed has no channel.")
        title = _t(ch, "title")
        for e in ch.findall("item")[:MAX_ITEMS]:
            items.append({"title": text_of(_t(e, "title"), 200), "link": _safe_link(_t(e, "link") or _t(e, "guid")),
                          "summary": text_of(_t(e, "description") or _t(e, CONTENT + "encoded")),
                          "published": _when(_t(e, "pubDate") or _t(e, DC + "date"))})
    elif tag.endswith("RDF"):
        ch = root.find(RSS1 + "channel")
        title = _t(ch, RSS1 + "title") if ch is not None else ""
        for e in root.findall(RSS1 + "item")[:MAX_ITEMS]:
            items.append({"title": text_of(_t(e, RSS1 + "title"), 200), "link": _safe_link(_t(e, RSS1 + "link")),
                          "summary": text_of(_t(e, RSS1 + "description")), "published": _when(_t(e, DC + "date"))})
    else:
        raise FeedError("That is not an RSS or Atom feed.")
    items = [i for i in items if i["title"]]
    return {"title": text_of(title, 120), "items": items}
