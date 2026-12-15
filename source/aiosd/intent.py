"""Understand the ask before acting (v0.8, smarter AI part 1).

Every ask is sorted into exactly one kind before a skill is picked. The answer is locked to the word list below by a
grammar, so neither the ask nor a page can make the model answer anything else, and this step has no tools.

  news     headlines, the latest on a topic                 routes: your feeds, web search, a news page in Firefox
  mail     mail in Thunderbird                              routes: the Thunderbird add-on only
  site     a named site or Firefox                          routes: the AI's Firefox tab, a plain read of the page
  files    files and folders the AI may read                routes: file search, then a question to the user
  system   the computer itself (disk, apps, network)        routes: a sandboxed command, then how to do it by hand
  general  everything else (weather, calendar included)     routes: web search, a search page in Firefox

The sentence shown on every task card ("Understood as: Mail · I will look in your mail through Thunderbird") is
fixed per kind here and never written by the model.

Licensed under the Apache License, Version 2.0.
"""
import re

KINDS = ("news", "mail", "site", "files", "system", "general")

LABEL = {"news": "News", "mail": "Mail", "site": "Site", "files": "Files", "system": "System", "general": "General"}

# Fixed, plain sentences for "Understood as" (never model text, never text from the ask or a page).
WHERE = {
    "news": "I will read your news feeds first, then search the web if they have nothing",
    "mail": "I will look in your mail through Thunderbird",
    "site": "I will open the site you named in Firefox",
    "files": "I will look in the folders I may read",
    "system": "I will check this computer with a command in the sandbox",
    "general": "I will search the web with the services you switched on",
}

GRAMMAR = "root ::= " + " | ".join(f'"{k}"' for k in KINDS)

_URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|io|gov|edu|sg|uk|co|ai|dev|app|info|news|tv|me|my|th|id|vn|ph|au|de|fr|jp|cn|in)\b(?:/\S*)?")
_FIREFOX = re.compile(r"(?i)\b(firefox|on google|google it|in (?:a |the )?browser)\b")
_NEWS = re.compile(r"(?i)\b(news|headlines?|what'?s happening|latest on|latest news|breaking)\b")
_MAIL = re.compile(r"(?i)\b(e-?mails?|mails?|inbox|thunderbird|unread)\b")

PROMPT = ("Sort the user's request into one kind. news: news or headlines. mail: their email. site: a named website or "
          "Firefox. files: their files or folders. system: this computer, its apps, disk, network or settings. "
          "general: anything else, including weather and calendar. Answer with the one word only.")


def named_site(text):
    """A web address or domain written in the ask, or None. A site ask is known without asking the model."""
    m = _URL.search(text or "")
    return m.group(0).rstrip(".,;:!?)") if m else None


def quick_kind(text):
    """Kinds that need no model: a written address or Firefox makes a site ask. None means ask the model."""
    t = text or ""
    if named_site(t) or _FIREFOX.search(t):
        return "site"
    return None


def guess_kind(text):
    """The no-model fallback (model not ready or its answer can't be read): plain word rules."""
    t = text or ""
    q = quick_kind(t)
    if q:
        return q
    if _MAIL.search(t):
        return "mail"
    if _NEWS.search(t):
        return "news"
    return "general"


def sort_ask(text, complete=None):
    """The kind of an ask: one of KINDS. `complete` is complete_once (messages, grammar=, max_tokens=) or None when
    no model is running. The model sees only the ask's first 400 characters and can only answer a word from KINDS."""
    q = quick_kind(text)
    if q:
        return q
    if complete is None:
        return guess_kind(text)
    try:
        out = complete([{"role": "system", "content": PROMPT},
                        {"role": "user", "content": (text or "")[:400]}], grammar=GRAMMAR, max_tokens=3)
        w = (out or "").strip().lower()
        return w if w in KINDS else guess_kind(text)
    except Exception:  # noqa: BLE001
        return guess_kind(text)


def understood_line(kind):
    """The fixed card line, e.g. "Understood as: Mail · I will look in your mail through Thunderbird"."""
    k = kind if kind in KINDS else "general"
    return f"Understood as: {LABEL[k]} · {WHERE[k]}"
