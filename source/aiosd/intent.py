"""Understand the ask before acting (v0.8, smarter AI part 1).

Every ask is sorted into exactly one kind before a skill is picked. The answer is locked to the word list below by a
grammar, so neither the ask nor a page can make the model answer anything else, and this step has no tools.

  news     headlines, the latest on a topic                 routes: your feeds, web search, a news page in Firefox
  mail     mail in Thunderbird                              routes: the Thunderbird add-on only
  site     a named site or Firefox                          routes: the AI's Firefox tab, a plain read of the page
  files    files and folders the AI may read                routes: file search, then a question to the user
  system   the computer itself (disk, apps, network)        routes: a sandboxed command, then how to do it by hand
  write    write, draft, explain or brainstorm from what the AI knows  route: the AI writes the answer (no search)
  general  everything else that needs facts from outside      routes: web search, a search page in Firefox

v0.8.1: the "write" kind (bug RT-1): "help me write a 200 words proposal" was sorted as general and shown as a web
search. A writing ask is answered by the model itself; web search runs only when the person asks for it. The word
rules (the fallback when the model can't be asked) also know files and system asks now, and sort_ask_how() says
whether the model sorted the ask or the word rules did, so the card can say so.

v0.8.2 (A10, bugs RT-2 and RT-3): three more kinds, so calendar, reminder and maths asks no longer read "I will search
the web" on the card, and broader word rules written from an everyday ask set (tests/fixtures/routing-everyday.json):

  calendar  their calendar, meetings, appointments, free time   routes: the calendar tools (adding or moving asks first)
  reminder  remind them of something later                      routes: a reminder (a routine you save)
  maths     sums, percentages, unit conversions, days between    routes: the calculator tool, no web search

The model sorter's prompt says that a web search for feeds and a price question are General, not News, and that a
summary in bullet points is Writing.

The sentence shown on every task card ("Understood as: Mail · I will look in your mail through Thunderbird") is
fixed per kind here and never written by the model.

Licensed under the Apache License, Version 2.0.
"""
import re

# "news" stays first: the sorting grammar starts with it (tests/fake_llama.py looks for that).
KINDS = ("news", "mail", "site", "files", "system", "write", "calendar", "reminder", "maths", "general")

LABEL = {"news": "News", "mail": "Mail", "site": "Site", "files": "Files", "system": "System", "write": "Writing",
         "calendar": "Calendar", "reminder": "Reminder", "maths": "Maths", "general": "General"}

# Fixed, plain sentences for "Understood as" (never model text, never text from the ask or a page).
WHERE = {
    "news": "I will read your news feeds first, then search the web if they have nothing",
    "mail": "I will look in your mail through Thunderbird",
    "site": "I will open the site you named in Firefox",
    "files": "I will look in the folders I may read",
    "system": "I will check this computer with a command in the sandbox",
    "write": "I will write the answer myself, with no web search",
    "calendar": "I will look at your calendar; adding or moving an event waits for your OK",
    "reminder": "I will set up a reminder; it is saved only when you press Save",
    "maths": "I will work it out with the calculator, with no web search",
    "general": "I will search the web with the services you switched on",
}

GRAMMAR = "root ::= " + " | ".join(f'"{k}"' for k in KINDS)

_URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|io|gov|edu|sg|uk|co|ai|dev|app|info|news|tv|me|my|th|id|vn|ph|au|de|fr|jp|cn|in)\b(?:/\S*)?")
_FIREFOX = re.compile(r"(?i)\b(firefox|on google|google it|in (?:a |the )?browser)\b")
_NEWS = re.compile(r"(?i)\b(news|headlines?|what'?s happening|latest on|latest news|breaking)\b")
# v0.8.2: more everyday ways of asking for the news (the word rules only; _NEWS is also used by websearch.py).
_NEWS_MORE = re.compile(r"(?i)\b(top\s+stories|(?:tech|technology|business|sports?|world|local|asia|political)\s+stories|"
                        r"stories\s+(?:from|about|on)\s+today|world\s+events|catch\s+me\s+up|"
                        r"what\s+happened\s+(?:in|around)\s+the\s+world|what'?s\s+new\s+(?:in|with)\b|"
                        r"(?:any\s+)?updates?\s+(?:on|about)\s+the\s+(?!\w+\s+(?:app|file|folder|order|parcel|delivery)\b))")
_MAIL = re.compile(r"(?i)\b(e-?mails?|e-?mail(?:ed|ing)|mails?|inbox|thunderbird|unread|messages?\s+i\s+sent|"
                   r"(?:reply|replied)\s+to\s+(?:my|the)\s+(?:message|mail)|(?:new\s+|any\s+)?messages?\s+from)\b")
# v0.8.1 word rules (used when the model can't be asked). Writing: an ask to write, draft, explain or brainstorm,
# unless it also asks for a search or for facts from outside ("latest", "price", "today").
_WRITE = re.compile(r"(?i)^\s*(?:(?:please|pls|hey|hi)[\s,]+)?(?:(?:can|could|would|will)\s+you\s+|help\s+me\s+(?:to\s+)?|"
                    r"i\s+(?:need|want)\s+(?:you\s+)?to\s+|let'?s\s+)?(?:write|draft|rewrite|re-?word|compose|"
                    r"brainstorm|outline|summari[sz]e|explain|describe|translate|come\s+up\s+with|"
                    r"proofread|polish|improve|make\s+(?:a|an|me\s+a)\s+(?:list|plan|poem|story|speech|pitch|"
                    r"proposal|outline|summary))\b")
_WRITE_THING = re.compile(r"(?i)\b(proposal|essay|poem|story|speech|pitch|cover\s+letter|letter|blog\s+post|"
                          r"article|paragraph|caption|tagline|slogan|outline|bio|summary|toast|eulogy|script)\b")
# v0.8.2: writing asks that don't start with a writing word ("Give me 5 bullet points summarising stoicism",
# "Make this friendlier: ...", "Give me ideas for a team-building activity").
_WRITE_MORE = re.compile(r"(?i)\b(bullet\s+points?|summari[sz]ing|in\s+(?:a\s+)?(?:\d+|one|two|three|five)\s+(?:words|"
                         r"sentences|lines|paragraphs)|(?:ideas|names|tips|suggestions|taglines|slogans)\s+for|"
                         r"give\s+me\s+(?:\d+|some|a\s+few|three|five|ten)\s+(?:ideas|names|tips|ways|suggestions)|"
                         r"make\s+(?:this|it|that|my\s+\w+(?:\s+\w+)?)\s+(?:sound\s+)?(?:more\s+\w+|less\s+\w+|"
                         r"shorter|longer|clearer|simpler|friendlier|nicer|politer|warmer|\w+er\b(?=\s*[:.,]))|"
                         r"say\s+(?:this|it)\s+(?:more\s+)?(?:nicely|politely|better))")
_NEEDS_WEB = re.compile(r"(?i)\b(search|google|look\s+up|latest|today'?s|current|price|prices|weather|forecast|"
                        r"opening\s+hours|news|web\s*page|website|this\s+page|url|https?://)\b")
_FILES = re.compile(r"(?i)\b(my\s+(?:files?|folders?|documents?|downloads?|pictures?|photos?|notes?|desktop)|"
                    r"(?:documents|downloads|pictures|desktop|home)\s+folder|in\s+(?:documents|downloads|pictures)|"
                    r"\.(?:pdf|docx?|xlsx?|pptx?|txt|csv|md|odt)\b|the\s+notes\s+i\s+wrote|spreadsheet|(?:the|my)\s+(?:pdf|"
                    r"document|file)|i\s+(?:saved|downloaded))\b")
# v0.8.2: "my Harbor project notes", "where did I save", "Word documents about ...", "the contract I downloaded".
_FILES_MORE = re.compile(r"(?i)\b(my\s+(?:[\w-]+\s+){1,3}(?:notes|files?|documents?|folders?|photos|pictures|pdfs?|"
                         r"scans?|spreadsheets?|slides)|(?:did|do|have)\s+i\s+(?:save|saved|download|downloaded|put|store|"
                         r"stored|keep|kept)|(?:word|excel|powerpoint|pdf)\s+(?:documents?|files?)|pdfs?\b|"
                         r"(?:rename|copy|move|delete|trash)\s+(?:the\s+|my\s+|this\s+)?(?:[\w-]+\s+){0,2}(?:file|files|"
                         r"folder|photos|pictures|documents?)|(?:make|create)\s+(?:a\s+)?(?:new\s+)?folder)\b")
_SYSTEM = re.compile(r"(?i)\b(disk\s+space|free\s+space|storage\s+(?:left|full)|memory|ram|cpu|wi-?fi|network|"
                     r"internet\s+connection|connected|bluetooth|battery|installed|version\s+of|which\s+version|"
                     r"(?:this|the|my)\s+(?:computer|pc|laptop|machine|system)|slow|running\s+apps|processes|"
                     r"service|systemd|logs?|terminal|command\s+line|kernel|update[sd]?|upgrade)\b")
# v0.8.2: sound, screen, apps to install, "sluggish", "what Python version do I have".
_SYSTEM_MORE = re.compile(r"(?i)\b(volume|mute|unmute|no\s+sound|sound\s+(?:settings|output|is)|brightness|brighter|"
                          r"dimmer|display\s+settings|screen\s+resolution|sluggish|lagg?ing|storage|^\s*(?:please\s+)?(?:install|uninstall|reinstall)|"
                          r"version\s+(?:do\s+i\s+have|is\s+installed)|printer|usb|keyboard\s+layout)\b")
_REMIND = re.compile(r"(?i)\b(remind\s+(?:me|us)|reminders?\b|(?:don'?t|do\s+not)\s+let\s+me\s+forget|"
                     r"make\s+sure\s+i\s+(?:don'?t\s+forget|remember)|ping\s+me\s+(?:at|in|on|tomorrow|tonight|every)|"
                     r"nudge\s+me|alarm\s+(?:for|at))")
_CALENDAR = re.compile(r"(?i)\b(calendar|agenda|appointments?|(?:my|our|the|next|this|today'?s|tomorrow'?s|"
                       r"\d\s*(?:am|pm)|\d{1,2}[:.]\d\d)\s+(?:\w+\s+)?(?:meetings?|calls?)|meetings?\s+(?:today|tomorrow|"
                       r"on|at|this|next)|my\s+schedule|on\s+my\s+schedule|"
                       r"anything\s+scheduled|(?:am|are)\s+(?:i|we)\s+(?:free|busy|available)|free\s+(?:on|at|this|next)\s+"
                       r"(?:mon|tue|wed|thu|fri|sat|sun|week|morning|afternoon|evening)\w*|my\s+(?:next\s+)?events?|"
                       r"(?:book|block)\s+(?:a\s+|some\s+)?(?:slot|time)|invites?\b|reschedule)\b")
_MATHS = re.compile(r"(?i)(\d[\d,]*(?:\.\d+)?\s*(?:[+*/×÷^]|\s-\s|\sx\s|plus|minus|times|multiplied\s+by|divided\s+by|"
                    r"to\s+the\s+power\s+of)\s*\$?\d|\d\s*%\s+(?:of|off)\b|\bpercent(?:age)?\s+of\b|"
                    r"\b\d+(?:\.\d+)?\s*%\s+(?:gst|vat|tax|tip|discount)|\b(?:gst|vat|tax|tip|discount)\s+(?:on|of)\s+\$?\d|"
                    r"\bhow\s+many\s+(?:days|weeks|months|years|hours|minutes|seconds)\s+(?:until|till|to|between|since|"
                    r"from|left|are\s+there)|\b(?:days|weeks)\s+(?:until|till|left\s+until)\b|"
                    r"\b\d+\s+(?:days|weeks|months)\s+(?:from|after|before)\s+(?:today|now|tomorrow|\d)|"
                    r"\bwhat\s+day\s+(?:of\s+the\s+week\s+)?(?:is|was|will)\s+\d|\b(?:calculate|compute)\b|\bwork\s+out\s+(?:how\s+"
                    r"(?:much|many)|the\s+(?:total|sum|cost|difference|average|percentage))|"
                    r"\bsquare\s+root|\baverage\s+of\s+\d|\bsum\s+of\s+\d|\bsplit\s+\$?\d[\d,.]*\s+(?:between|among|by|into|"
                    r"\d|ways)|\bconvert\s+[\d.,]+\s*(?:km|kilomet\w+|miles?|m|metres?|meters?|cm|mm|inch(?:es)?|feet|foot|"
                    r"ft|kg|kilos?|kilograms?|g|grams?|lbs?|pounds?|ounces?|oz|litres?|liters?|ml|gallons?|cups?|°?[cf]|"
                    r"celsius|fahrenheit|hours?|minutes?|seconds?|days?|weeks?)\b|\bhow\s+many\s+(?:km|kilomet\w+|miles|"
                    r"metres|meters|cm|inches|feet|grams|kg|pounds|ounces|litres|liters|cups|ml)\s+(?:is|are|in)\b)")
# Facts from outside that a calculator can't know: these stay General (web search).
_MATHS_WEB = re.compile(r"(?i)\b(exchange\s+rate|usd|sgd|eur|gbp|myr|jpy|rmb|cny|thb|idr|aud|currency|price\s+of|"
                        r"cost\s+of|stock|shares?|bitcoin|crypto)\b")

PROMPT = ("Sort the user's request into one kind. news: news, headlines or the latest on a topic in the news. "
          "mail: their email. site: a named website or Firefox. files: their files or folders. system: this computer, "
          "its apps, disk, memory, network, sound, screen, terminal or settings. write: write, draft, rewrite, "
          "summarise, translate, explain or brainstorm something from what you already know (a proposal, letter, "
          "essay, poem, bullet points, ideas), with no need to look anything up. calendar: their calendar, meetings, "
          "appointments or free time. reminder: remind them of something later. maths: a sum, a percentage, a unit "
          "conversion or days between dates, worked out with a calculator. general: anything else that needs facts "
          "from outside: a web search, weather, prices, shops, places, opening hours. Examples: 'Search the web for "
          "RSS feeds' is general (a web search, not news). 'How much is a kilo of rice at FairPrice?' is general (a "
          "price). 'Summarise stoicism in five bullet points' is write. 'Am I free on Friday?' is calendar. 'Remind me "
          "to call Tan at 3' is reminder. 'What's 15% of 240?' is maths. Answer with the one word only.")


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
    """The no-model fallback (model not ready, its answer can't be read, or cloud mode): plain word rules, in order."""
    t = text or ""
    q = quick_kind(t)
    if q:
        return q
    if _REMIND.search(t):
        return "reminder"
    if _MAIL.search(t):
        return "mail"
    if _NEWS.search(t) or _NEWS_MORE.search(t):
        return "news"
    if _FILES.search(t) or _FILES_MORE.search(t):
        return "files"
    if _CALENDAR.search(t):
        return "calendar"
    if _MATHS.search(t) and not _MATHS_WEB.search(t):
        return "maths"
    if (_WRITE.search(t) or _WRITE_MORE.search(t) or _WRITE_THING.search(t) and re.search(r"(?i)\b(write|draft|help\s+me)\b", t)) \
            and not _NEEDS_WEB.search(t):
        return "write"
    if _SYSTEM.search(t) or _SYSTEM_MORE.search(t):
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
