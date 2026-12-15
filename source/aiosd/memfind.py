"""Svareon v0.8: how a task finds its memory notes (Settings > Storage > Memory > Finding notes).

v0.7 sent a note when either search found it: the word search matched any word of 3 or more letters ("find", "from",
"give" pulled in unrelated notes) and the meaning search kept anything with a distance under 0.75. It also missed notes
it should have found:
  * a note edited in the Memory app or any editor kept its OLD words in the word index (the index had no update
    trigger), so its new words found nothing;
  * "invoices" didn't find a note that says "invoice" (no word stems);
  * an ask full of common words ranked notes full of "the" and "from" first, so the right note fell off the list;
  * "Always in mind" notes past the first 12 were never searched at all.
aiosd.Store rebuilds the word index with stems and an update trigger; this module holds the matching rules.

Rules (strictness):
  balanced  the word search and the meaning search both find the note, or one is very sure: a very close meaning
            (distance under SURE) or two or more real words in common
  strict    both searches must find it (no meaning model: two or more real words in common)
  loose     either search is enough, as in v0.7, but with common words ignored
Without a meaning model, balanced and strict need two real words in common.

The settings here are human-only: the desk changes them through POST /api/settings, the AI has no tool for them, and
the prompt guard refuses and logs any ask to change them (guard.py, protect.py).

Licensed under the Apache License, Version 2.0.
"""
import re

MODES = ("balanced", "strict", "loose")
LOOKUP_CHOICES = (2, 4, 8)
HOT_CHOICES = (4, 8, 12)
WORDS_CHOICES = (300, 600, 1200, 2000)
DEFAULTS = {"memory_match": "balanced", "memory_lookup": 4, "memory_hot": 12, "memory_words": 600, "memory_archive": True}
KEEP = 0.55       # meaning distance a note must beat to count as found by meaning (v0.7: 0.75)
SURE = 0.35       # very close in meaning: enough on its own in Balanced
LOOSE_KEEP = 0.75  # Loose keeps v0.7's meaning cutoff ("either search is enough, as in v0.7")

# Everyday words that say nothing about which note is meant. Kept short and plain on purpose.
STOP = frozenset("""
the and for are but not you your yours all any can had has have her him his how its our out was were who why with
what when where which while this that these those them they their there then than from into onto about above after
again also been before being below between both did does doing done down during each few more most other over own
same some such only off once too very just should would could will shall may might must let lets get gets got give
gives gave given find finds found show shows shown tell tells told please thanks thank need needs want wants make
makes made look looks looking see seen say says said use uses used using know like help me my mine i'm it's
today yesterday tomorrow now last next week month year day days time times thing things something anything
everything stuff one two new old good bad big small lot lots much many way ways back here just still even
ask asks asked send sent check checks put take took bring bringing keep kept go goes going come comes came
""".split())


def setting(store, key):
    """A Finding notes setting, checked against its choices (a bad stored value falls back to the default)."""
    d = DEFAULTS[key]
    v = store.setting(key, d)
    try:
        if key == "memory_match":
            return v if v in MODES else d
        if key == "memory_archive":
            return v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
        v = int(v)
    except (TypeError, ValueError):
        return d
    ch = {"memory_lookup": LOOKUP_CHOICES, "memory_hot": HOT_CHOICES, "memory_words": WORDS_CHOICES}[key]
    return v if v in ch else d


def settings(store):
    return {k: setting(store, k) for k in DEFAULTS}


def stem(w):
    """A rough word stem, the same idea as the index's: invoices -> invoic, invoice -> invoic, meeting -> meet."""
    w = w.lower()
    for suf in ("ings", "ing", "ies", "es", "ed", "s", "e", "y"):
        if len(w) - len(suf) >= 3 and w.endswith(suf):
            return w[:-len(suf)]
    return w


def words(text, limit=16):
    """The real words of an ask: 3 or more letters, common words left out, each once, in order."""
    out, seen = [], set()
    for w in re.findall(r"[^\W_]{3,}", (text or "").lower()):
        if w in STOP or w.isdigit():
            continue
        s = stem(w)
        if s in seen:
            continue
        seen.add(s)
        out.append(w)
        if len(out) >= limit:
            break
    return out


def ignored(text):
    """The common words of an ask that were left out (for Try an ask)."""
    got = []
    for w in re.findall(r"[^\W_]{3,}", (text or "").lower()):
        if w in STOP and w not in got:
            got.append(w)
    return got


def shared(ask_words, note_text):
    """The ask's real words that the note also has (by stem)."""
    have = {stem(w) for w in re.findall(r"[^\W_]{3,}", (note_text or "").lower())}
    return [w for w in ask_words if stem(w) in have]


def fts_query(ask_words):
    """The word index query: any of the real words, each also as a prefix of its stem (meet* finds meeting)."""
    parts = []
    for w in ask_words:
        parts.append(f'"{w}"')
        s = stem(w)
        if s != w and len(s) >= 3:
            parts.append(f'"{s}"*')
    return " OR ".join(parts)


def closeness(d):
    """Plain words for a meaning distance."""
    if d is None:
        return ""
    if d < SURE:
        return "very close"
    if d < KEEP:
        return "close"
    if d < LOOSE_KEEP:
        return "loosely related"
    return "not close"


def decide(mode, n_words, dist, meaning_on):
    """(keep, why) for one note. n_words: real words in common; dist: meaning distance or None."""
    by_word = n_words > 0
    cut = LOOSE_KEEP if mode == "loose" else KEEP
    by_meaning = dist is not None and dist < cut
    sure_meaning = dist is not None and dist < SURE
    if not meaning_on:
        need = 1 if mode == "loose" else 2
        if n_words >= need:
            return True, ("Word search found it" if mode == "loose" else f"{n_words} real words in common")
        return False, ("No real word in common" if n_words == 0 else "Only 1 real word in common; 2 are needed without "
                                                                     "the meaning search")
    if mode == "loose":
        if by_word and by_meaning:
            return True, "Both searches found it"
        if by_word or by_meaning:
            return True, "Word search found it" if by_word else "Meaning search found it"
        return False, "Neither search found it"
    if by_word and by_meaning:
        return True, "Both searches found it"
    if mode == "strict":
        return False, "Only the " + ("word" if by_word else "meaning") + " search found it" if (by_word or by_meaning) \
            else "Neither search found it"
    if sure_meaning:
        return True, "Very close in meaning"
    if n_words >= 2:
        return True, f"{n_words} real words in common"
    if by_word or by_meaning:
        return False, "Only the " + ("word" if by_word else "meaning") + " search found it, and it isn't very sure"
    return False, "Neither search found it"


def why_line(c, mode):
    """One line for the Home ring's hover and Try an ask: shared words, meaning, and which rule kept it."""
    parts = []
    if c.get("words"):
        parts.append("Shared words: " + ", ".join(c["words"]))
    if c.get("meaning"):
        parts.append("Meaning: " + c["meaning"])
    parts.append(f"{c.get('why', '')} · {mode.title()}")
    return " · ".join(p for p in parts if p)
