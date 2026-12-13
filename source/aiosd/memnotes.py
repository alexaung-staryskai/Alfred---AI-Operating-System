"""Memory as Markdown notes you can edit (Documents/Memory).

Each memory note is a Markdown file. The first lines may hold settings:

    ---
    tier: warm          (hot, warm or cold)
    pinned: false
    ---

[[Other note]] links one note to another; #tags group notes. The AI's search index
(the notes table with keyword and meaning search) follows the files: a file you edit
in any editor is picked up on the next sync, a note the AI saves becomes a new file.

The Memory app shows the notes, a mind map (You in the middle, tags around, notes
around their tag, at most 150 notes) and a link graph.

Licensed under the Apache License, Version 2.0.
"""
import os
import re
import time

LINK = re.compile(r"\[\[([^\]\n|]{1,80})(?:\|[^\]\n]*)?\]\]")
TAG = re.compile(r"(?:(?<=\s)|^)#([A-Za-z][\w-]{1,30})")
FRONT = re.compile(r"\A---\n(.*?)\n---\n?", re.S)
MAP_LIMIT = 150


def slug(title):
    s = re.sub(r"[^\w\s-]", "", title).strip()
    s = re.sub(r"\s+", " ", s)[:60]
    return s or "Note"


def parse(text):
    meta, body = {}, text
    m = FRONT.match(text)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip().lower()] = v.strip()
        body = text[m.end():]
    return meta, body


def compose(meta, body):
    keep = {k: v for k, v in meta.items() if v not in (None, "")}
    if not keep:
        return body
    return "---\n" + "\n".join(f"{k}: {v}" for k, v in keep.items()) + "\n---\n" + body


class Notes:
    def __init__(self, folder):
        self.dir = folder
        self.folder = folder      # GET /api/notes reports it

    def ensure(self):
        os.makedirs(self.dir, exist_ok=True)

    def path(self, name):
        name = os.path.basename(name)
        if not name.endswith(".md"):
            name += ".md"
        return os.path.join(self.dir, name)

    def list(self):
        if not os.path.isdir(self.dir):
            return []
        out = []
        for f in sorted(os.listdir(self.dir)):
            if not f.endswith(".md") or f.startswith("."):
                continue
            p = os.path.join(self.dir, f)
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    text = fh.read(200_000)
                st = os.stat(p)
            except OSError:
                continue
            meta, body = parse(text)
            title = f[:-3]
            out.append({"name": title, "file": f, "tier": meta.get("tier", "warm"),
                        "pinned": meta.get("pinned", "false").lower() == "true", "source": meta.get("source", "you"),
                        "body": body, "links": sorted({l.strip() for l in LINK.findall(body)}),
                        "tags": sorted({t.lower() for t in TAG.findall(body)}), "modified": st.st_mtime,
                        "words": len(body.split())})
        return out

    def read(self, name):
        p = self.path(name)
        with open(p, encoding="utf-8", errors="replace") as f:
            text = f.read()
        meta, body = parse(text)
        return {"name": os.path.basename(p)[:-3], "tier": meta.get("tier", "warm"),
                "pinned": meta.get("pinned", "false").lower() == "true", "body": body}

    def write(self, name, body, tier=None, pinned=None, source=None, new=False):
        self.ensure()
        name = slug(name)
        p = self.path(name)
        if new and os.path.exists(p):
            for i in range(2, 500):
                if not os.path.exists(self.path(f"{name} {i}")):
                    name, p = f"{name} {i}", self.path(f"{name} {i}")
                    break
        meta = {}
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                meta, _old = parse(f.read())
        if tier in ("hot", "warm", "cold"):
            meta["tier"] = tier
        if pinned is not None:
            meta["pinned"] = "true" if pinned else "false"
        if source and "source" not in meta:
            meta["source"] = source
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(compose(meta, body.rstrip() + "\n"))
        os.replace(tmp, p)
        return name

    def rename(self, old, new):
        new = slug(new)
        po, pn = self.path(old), self.path(new)
        if not os.path.exists(po):
            raise ValueError("There is no note with that name.")
        if not new:
            raise ValueError("Give the note a name.")
        if os.path.exists(pn):
            raise ValueError("A note with that name exists.")
        os.rename(po, pn)
        # Keep links pointing at the note.
        for n in self.list():
            if old in n["links"]:
                body = re.sub(r"\[\[" + re.escape(old) + r"(\|[^\]]*)?\]\]", lambda m: f"[[{new}{m.group(1) or ''}]]", n["body"])
                self.write(n["name"], body)
        return new

    def delete(self, name):
        p = self.path(name)
        if os.path.exists(p):
            os.remove(p)

    # ---- views
    def graph(self, limit=MAP_LIMIT):
        notes = self.list()
        notes.sort(key=lambda n: (not n["pinned"], {"hot": 0, "warm": 1, "cold": 2}.get(n["tier"], 1), -n["modified"]))
        shown = notes[:limit]
        names = {n["name"].lower(): n["name"] for n in shown}
        nodes = [{"id": n["name"], "tier": n["tier"], "pinned": n["pinned"], "tags": n["tags"],
                  "degree": 0, "words": n["words"]} for n in shown]
        deg = {n["id"]: 0 for n in nodes}
        edges, missing = [], set()
        for n in shown:
            for l in n["links"]:
                tgt = names.get(l.lower())
                if tgt:
                    if tgt != n["name"]:
                        edges.append({"from": n["name"], "to": tgt})
                        deg[n["name"]] += 1
                        deg[tgt] += 1
                else:
                    missing.add(l)
        for nd in nodes:
            nd["degree"] = deg[nd["id"]]
        return {"nodes": nodes, "edges": edges, "missing": sorted(missing)[:50], "total": len(notes),
                "hidden": max(0, len(notes) - limit)}

    def mindmap(self, limit=MAP_LIMIT):
        g = self.graph(limit)
        groups = {}
        for nd in g["nodes"]:
            key = nd["tags"][0] if nd["tags"] else ("pinned" if nd["pinned"] else "other")
            groups.setdefault(key, []).append(nd["id"])
        branches = [{"label": k, "notes": v} for k, v in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
        return {"root": "You", "branches": branches, "total": g["total"], "hidden": g["hidden"]}


def now():
    return time.time()
