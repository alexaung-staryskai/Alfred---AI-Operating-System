"""Tool-call checking and repair.

Small models sometimes write a tool call that is almost right: JSON with a trailing
comma or single quotes, a number as text, a missing field, a tool that doesn't
exist. Before a call runs, check() compares it with the tool's schema:

  * fixable mistakes are fixed here (JSON syntax, "5" for 5, "true" for true,
    one string for a list of strings, unknown fields dropped)
  * anything else comes back as a problem, and the agent asks the model once to
    write the call again with the problem named; a second bad call is stopped

Licensed under the Apache License, Version 2.0.
"""
import json
import math
import re


def _loose_json(raw):
    """Parse JSON the way models tend to break it."""
    raw = (raw or "").strip()
    if not raw:
        return {}, None
    try:
        v = json.loads(raw)
        return v, None
    except ValueError:
        pass
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    if "'" in t and '"' not in t:
        t = re.sub(r"'([^']*)'", lambda m: json.dumps(m.group(1)), t)   # single-quoted strings
    t = re.sub(r",\s*([}\]])", r"\1", t)                       # trailing commas
    t = re.sub(r"(?<=[{,])\s*([A-Za-z_]\w*)\s*:", r'"\1":', t)  # unquoted keys
    if t.count("{") > t.count("}"):
        t += "}" * (t.count("{") - t.count("}"))
    try:
        return json.loads(t), "fixed the JSON"
    except ValueError as e:
        return None, f"the arguments are not valid JSON ({e.msg})"


def _coerce(val, spec):
    typ = spec.get("type")
    if typ == "string":
        if isinstance(val, str):
            return val, None
        if isinstance(val, (int, float, bool)):
            return str(val).lower() if isinstance(val, bool) else str(val), "turned a value into text"
        if isinstance(val, list) and all(isinstance(x, str) for x in val):
            return " ".join(val), "joined a list into text"
        return None, "should be text"
    if typ == "integer":
        if isinstance(val, bool):
            return None, "should be a whole number"
        if isinstance(val, int):
            return val, None
        if isinstance(val, float) and val.is_integer():
            return int(val), "turned a number into a whole number"
        if isinstance(val, str) and re.fullmatch(r"\s*-?\d+\s*", val):
            return int(val), "turned text into a number"
        return None, "should be a whole number"
    if typ == "number":
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            if isinstance(val, float) and not math.isfinite(val):
                return None, "should be a real number (not infinity or NaN)"
            return val, None
        if isinstance(val, str):
            try:
                f = float(val)
                if math.isfinite(f):
                    return f, "turned text into a number"
            except ValueError:
                pass
        return None, "should be a number"
    if typ == "boolean":
        if isinstance(val, bool):
            return val, None
        if isinstance(val, str) and val.strip().lower() in ("true", "yes", "1", "false", "no", "0"):
            return val.strip().lower() in ("true", "yes", "1"), "turned text into true or false"
        if val in (0, 1):
            return bool(val), "turned a number into true or false"
        return None, "should be true or false"
    if typ == "array":
        item = spec.get("items", {})
        if isinstance(val, str):
            val = [val]
            note = "turned one value into a list"
        elif isinstance(val, list):
            note = None
        else:
            return None, "should be a list"
        out = []
        for x in val:
            y, n = _coerce(x, item) if item else (x, None)
            if y is None:
                return None, "has a list item of the wrong kind"
            note = note or n
            out.append(y)
        return out, note
    if typ == "object":
        return (val, None) if isinstance(val, dict) else (None, "should be an object")
    return val, None


def check(call, tools):
    """Return (args or None, fixes [str], problem str or None)."""
    fn = call.get("function", {})
    name = (fn.get("name") or "").strip()
    schema = next((t["function"] for t in tools if t["function"]["name"] == name), None)
    if not schema:
        near = [t["function"]["name"] for t in tools if name and (name in t["function"]["name"] or t["function"]["name"] in name)]
        hint = f" Did you mean {near[0]}?" if near else ""
        return None, [], f"there is no tool called '{name}'.{hint}"
    raw = fn.get("arguments")
    if isinstance(raw, dict):
        args, fix = raw, None
    else:
        args, fix = _loose_json(raw)
    if args is None:
        return None, [], fix
    if not isinstance(args, dict):
        return None, [], "the arguments must be an object with named fields"
    fixes = [fix] if fix else []
    props = schema["parameters"].get("properties", {})
    req = schema["parameters"].get("required", [])
    out = {}
    for k, v in args.items():
        if k not in props:
            fixes.append(f"dropped the unknown field '{k}'")
            continue
        if v is None:
            continue
        y, note = _coerce(v, props[k])
        if y is None:
            return None, fixes, f"the field '{k}' {note}"
        if note:
            fixes.append(f"{k}: {note}")
        out[k] = y
    missing = [k for k in req if k not in out or out[k] in ("", [])]
    if missing:
        return None, fixes, "missing " + ", ".join(f"'{k}'" for k in missing)
    return out, fixes, None


def repair_prompt(call, problem, tools):
    name = call.get("function", {}).get("name", "")
    schema = next((t["function"] for t in tools if t["function"]["name"] == name), None)
    shape = json.dumps(schema["parameters"]) if schema else ", ".join(t["function"]["name"] for t in tools)
    return (f"Your call to the tool '{name}' could not run: {problem}. Write the tool call again, correctly. "
            f"{'Its fields: ' if schema else 'Tools that exist: '}{shape}")
