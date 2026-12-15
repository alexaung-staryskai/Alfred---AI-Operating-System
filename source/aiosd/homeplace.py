"""Home place (Settings > You): the city and country that weather and briefings use when an ask names no place.

The list is offline: the cities of the time-zone list (zone.tab, with the country names from iso3166.tab), so
picking needs no network. A city that is not on that list can be typed, with its country picked from the list.
The suggestion comes from the computer's time zone (Asia/Singapore -> Singapore, Singapore).

Only the person sets it, from the desk (the setting "home_place"); the AI has no tool for it and an ask to change
it is refused by the guard like any other settings change. With no home place set, a weather ask that names no
place asks the person for the place instead of guessing one.

Licensed under the Apache License, Version 2.0.
"""
import re

import timezones

CITY_RX = re.compile(r"^[^\W\d_][\w .'’()-]{0,58}$", re.U)


def countries():
    """[{cc, name}] sorted by name."""
    return sorted(({"cc": cc, "name": n} for cc, n in timezones._countries().items()), key=lambda c: c["name"])


def places(query="", limit=40):
    """Cities to pick from: [{city, country, cc, zone}], filtered by `query` (city or country)."""
    q = (query or "").strip().lower()
    out = []
    for z in timezones.zones():
        if not z.get("cc"):
            continue
        p = {"city": z["city"], "country": z["country"], "cc": z["cc"], "zone": z["name"]}
        if q and q not in p["city"].lower() and q not in p["country"].lower():
            continue
        out.append(p)
    out.sort(key=lambda p: (not p["city"].lower().startswith(q), p["city"]))
    return out[:limit]


def suggest():
    """The place of the computer's time zone, or None."""
    zone, _ = timezones.system_zone()
    if not zone or timezones.is_utc(zone):
        return None
    for z in timezones.zones():
        if z["name"] == zone and z.get("cc"):
            return {"city": z["city"], "country": z["country"], "cc": z["cc"], "zone": zone,
                    "why": "From this computer's time zone."}
    return None


def clean(value):
    """A stored home place from what the desk sent ({city, cc} or {city, country}), or None to clear.
    Raises ValueError with words for the person."""
    if value in (None, "", {}):
        return None
    if not isinstance(value, dict):
        raise ValueError("Pick a city and a country.")
    city = " ".join(str(value.get("city") or "").split())
    if not city or not CITY_RX.match(city):
        raise ValueError("Type the city's name in letters (up to 60).")
    byc = timezones._countries()
    cc = str(value.get("cc") or "").upper()
    if cc not in byc:
        names = {n.lower(): c for c, n in byc.items()}
        cc = names.get(str(value.get("country") or "").strip().lower(), "")
    if cc not in byc:
        raise ValueError("Pick the country from the list.")
    return {"city": city, "country": byc[cc], "cc": cc}


def words(place):
    """"Singapore, Singapore" -> "Singapore"; "Leeds, Britain (UK)" stays."""
    if not place:
        return ""
    return place["city"] if place["city"] == place["country"] else f'{place["city"]}, {place["country"]}'


def query(place):
    """What the weather reader looks up: the city with its country, so the right one of two same-named towns wins."""
    if not place:
        return ""
    return place["city"] if place["city"] == place["country"] else f'{place["city"]}, {place["country"]}'


def prompt_line(place):
    if place:
        return (f"The user's home place (set by them in Settings > You): {words(place)}. Use it for weather and "
                "briefings when the ask names no place.")
    return ("The user has not set a home place. If a weather ask names no place, ask them which place; "
            "never guess one.")


# Words that stand for "where I am", not a place: read as no place named.
_HERE = {"here", "my location", "current location", "my current location", "home", "my home", "my city", "my town",
         "local", "near me", "where i am", "my place", "home place", "my area", "user location", "unknown"}


def _norm(s):
    return " ".join(re.sub(r"[^\w]+", " ", (s or "").lower()).split())


def allowed(place_arg, asks, home):
    """Whether the weather tool may look up `place_arg`.
    Returns (query, "") when it may, or ("", words for the model) when it may not.
    A place is allowed when the user's own asks name it, or when it is the home place."""
    p = _norm(place_arg)
    if p in _HERE:
        p, place_arg = "", ""
    if not p:
        if home:
            return query(home), ""
        return "", ("Not done: the user has not set a home place and the ask names no place. Ask the user which "
                    "place they mean (they can also set a home place in Settings > You). Don't guess one.")
    if home:
        hc, hn = _norm(home["city"]), _norm(home["country"])
        if p in (hc, f"{hc} {hn}", hn) or p.startswith(hc + " "):
            return query(home), ""
    said = " " + _norm(" ".join(asks or [])) + " "
    first = p.split(" ")
    # The ask must name the place itself: every word of the city part ("new york"), the country part may be left out.
    city_part = _norm(str(place_arg).split(",")[0])
    if city_part and f" {city_part} " in said:
        return str(place_arg).strip()[:80], ""
    if first and all(f" {w} " in said for w in first):
        return str(place_arg).strip()[:80], ""
    if home:
        return "", (f"Not done: “{str(place_arg)[:60]}” is not a place the user named. Use the place in their ask, or "
                    f"their home place ({words(home)}) if the ask names none.")
    return "", (f"Not done: “{str(place_arg)[:60]}” is not a place the user named, and they have not set a home "
                "place. Ask the user which place they mean; don't guess one.")
