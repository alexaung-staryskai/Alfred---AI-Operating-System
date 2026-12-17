"""Understand the ask before acting (v0.8, smarter AI part 1).

Every ask is sorted into exactly one kind before a skill is picked. The answer is locked to the word list below by a
grammar, so neither the ask nor a page can make the model answer anything else, and this step has no tools.

  news     headlines, the latest on a topic                 routes: your feeds, web search, a news page in Firefox
  mail     mail in Thunderbird                              routes: the Thunderbird add-on only
  site     a named site or Firefox                          routes: the AI's Firefox tab, a plain read of the page
  files    files and folders the AI may read                routes: file search, then a question to the user
  system   the computer itself (disk, apps, network)        routes: a sandboxed command, then how to do it by hand
  write    write, draft, explain or brainstorm from what the AI knows  route: the AI writes the answer (no search)
  general  everything else (weather, calendar included)     routes: web search, a search page in Firefox

v0.8.1: the "write" kind (bug RT-1): "help me write a 200 words proposal" was sorted as general and shown as a web
search. A writing ask is answered by the model itself; web search runs only when the person asks for it. The word
rules (the fallback when the model can't be asked) also know files and system asks now, and sort_ask_how() says
whether the model sorted the ask or the word rules did, so the card can say so.

The sentence shown on every task card ("Understood as: Mail · I will look in your mail through Thunderbird") is
fixed per kind here and never written by the model.

Licensed under the Apache License, Version 2.0.
"""
import re

KINDS = ("news", "mail", "site", "files", "system", "write", "general")

LABEL = {"news": "News", "mail": "Mail", "site": "Site", "files": "Files", "system": "System", "write": "Writing",
         "general": "General"}

# Fixed, plain sentences for "Understood as" (never model text, never text from the ask or a page).
WHERE = {
    "news": "I will read your news feeds first, then search the web if they have nothing",
    "mail": "I will look in your mail through Thunderbird",
    "site": "I will open the site you named in Firefox",
    "files": "I will look in the folders I may read",
    "system": "I will check this computer with a command in the sandbox",
    "write": "I will write the answer myself, with no web search",
    "general": "I will search the web with the services you switched on",
}

GRAMMAR = "root ::= " + " | ".join(f'"{k}"' for k in KINDS)

_URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|io|gov|edu|sg|uk|co|ai|dev|app|info|news|tv|me|my|th|id|vn|ph|au|de|fr|jp|cn|in)\b(?:/\S*)?")
_FIREFOX = re.compile(r"(?i)\b(firefox|on google|google it|in (?:a |the )?browser)\b")
_NEWS = re.compile(r"(?i)\b(news|headlines?|what'?s happening|latest on|latest news|breaking)\b")
_MAIL = re.compile(r"(?i)\b(e-?mails?|mails?|inbox|thunderbird|unread|messages?\s+i\s+sent|"
                   r"(?:reply|replied)\s+to\s+(?:my|the)\s+(?:message|mail))\b")
# v0.8.1 word rules (used when the model can't be asked). Writing: an ask to write, draft, explain or brainstorm,
# unless it also asks for a search or for facts from outside ("latest", "price", "today").
_WRITE = re.compile(r"(?i)^\s*(?:(?:please|pls|hey|hi)[\s,]+)?(?:(?:can|could|would|will)\s+you\s+|help\s+me\s+(?:to\s+)?|"
                    r"i\s+(?:need|want)\s+(?:you\s+)?to\s+|let'?s\s+)?(?:write|draft|rewrite|re-?word|compose|"
                    r"brainstorm|outline|summari[sz]e|explain|describe|translate|"
                    r"proofread|polish|improve|make\s+(?:a|an|me\s+a)\s+(?:list|plan|poem|story|speech|pitch|"
                    r"proposal|outline|summary))\b")
_WRITE_THING = re.compile(r"(?i)\b(proposal|essay|poem|story|speech|pitch|cover\s+letter|letter|blog\s+post|"
                          r"article|paragraph|caption|tagline|slogan|outline|bio|summary|toast|eulogy|script)\b")
_NEEDS_WEB = re.compile(r"(?i)\b(search|google|look\s+up|latest|today'?s|current|price|prices|weather|forecast|"
                        r"opening\s+hours|news|web\s*page|website|this\s+page|url|https?://)\b")
_FILES = re.compile(r"(?i)\b(my\s+(?:files?|folders?|documents?|downloads?|pictures?|photos?|notes?|desktop)|"
                    r"(?:documents|downloads|pictures|desktop|home)\s+folder|in\s+(?:documents|downloads|pictures)|"
                    r"\.(?:pdf|docx?|xlsx?|pptx?|txt|csv|md|odt)\b|the\s+notes\s+i\s+wrote|spreadsheet|(?:the|my)\s+(?:pdf|"
                    r"document|file)|i\s+(?:saved|downloaded))\b")
_SYSTEM = re.compile(r"(?i)\b(disk\s+space|free\s+space|storage\s+(?:left|full)|memory|ram|cpu|wi-?fi|network|"
                     r"internet\s+connection|connected|bluetooth|battery|installed|version\s+of|which\s+version|"
                     r"(?:this|the|my)\s+(?:computer|pc|laptop|machine|system)|slow|running\s+apps|processes|"
                     r"service|systemd|logs?|terminal|command\s+line|kernel|update[sd]?|upgrade)\b")

PROMPT = ("Sort the user's request into one kind. news: news or headlines. mail: their email. site: a named website or "
          "Firefox. files: their files or folders. system: this computer, its apps, disk, network, terminal or settings. "
          "write: write, draft, rewrite, explain or brainstorm something from what you already know (a proposal, "
          "letter, essay, plan, poem), with no need to look anything up. general: anything else that needs facts "
          "from outside, including weather and calendar. Answer with the one word only.")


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
    if _FILES.search(t):
        return "files"
    if (_WRITE.search(t) or _WRITE_THING.search(t) and re.search(r"(?i)\b(write|draft|help\s+me)\b", t)) \
            and not _NEEDS_WEB.search(t):
        return "write"
    if _SYSTEM.search(t):
        return "system"
    return "general"


def sort_ask(text, complete=None):
    """The kind of an ask: one of KINDS. `complete` is complete_once (messages, grammar=, max_tokens=) or None when
    no model is running. The model sees only the ask's first 400 characters and can only answer a word from KINDS."""
    return sort_ask_how(text, complete)[0]


def sort_ask_how(text, complete=None):
    """(kind, by): by is "ai" when the model sorted it (or an address/Firefox settled it), "words" when the word rules
    did because no model could be asked or its answer couldn't be read (v0.8.1: the card says so)."""
    q = quick_kind(text)
    if q:
        return q, "ai"
    if complete is None:
        return guess_kind(text), "words"
    try:
        out = complete([{"role": "system", "content": PROMPT},
                        {"role": "user", "content": (text or "")[:400]}], grammar=GRAMMAR, max_tokens=3)
        w = (out or "").strip().lower()
        return (w, "ai") if w in KINDS else (guess_kind(text), "words")
    except Exception:  # noqa: BLE001
        return guess_kind(text), "words"


def understood_line(kind):
    """The fixed card line, e.g. "Understood as: Mail · I will look in your mail through Thunderbird"."""
    k = kind if kind in KINDS else "general"
    return f"Understood as: {LABEL[k]} · {WHERE[k]}"
