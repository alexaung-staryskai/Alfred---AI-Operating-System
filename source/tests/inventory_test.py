#!/usr/bin/env python3
"""Apps inventory tests (aiosd/inventory.py and the /api/apps routes).

Part 1 reads the made-up records in tests/fixtures/inventory directly: dpkg status and file lists, apt's extended
states and history, the Svareon base list, Flatpak installs with their permissions, .desktop files, /etc/group and
file owners and permissions. Part 2 talks to a running copy of the service (started by tests/run-inventory-test.sh):
the list, details, Open, Remove behind its card, Export and the AI models tab.

  inventory_test.py --src DIR [--base http://127.0.0.1:7950 --tmp DIR]     (without --base only part 1 runs)

Licensed under the Apache License, Version 2.0.
"""
import argparse
import json
import os
import shutil
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--src", required=True)
ap.add_argument("--base", default="")
ap.add_argument("--tmp", default="")
a = ap.parse_args()
sys.path.insert(0, os.path.join(a.src, "aiosd"))
import inventory  # noqa: E402

FX = os.path.join(a.src, "tests", "fixtures", "inventory")
TOKEN = os.environ.get("AIOS_TOKEN", "")
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
res = []


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:300]}" if detail and not ok else ""), flush=True)


def by_id(apps):
    return {x["id"]: x for x in apps}


# ------------------------------------------------------------------ part 1: the records
for k in ("AIOS_APP_REMOVE", "AIOS_INV_ROOT", "AIOS_INV_HOME", "AIOS_BASE_PACKAGES"):
    os.environ.pop(k, None)
inv = inventory.Inventory(root=FX + "/root", home=FX + "/home", user="alex")
t0 = time.time()
pub = inv.public()
scan_s = time.time() - t0
A = by_id(pub["apps"])

check("reads the records: apps with a window, tools you installed, Flatpaks and Svareon itself",
      {"deb:foot", "deb:gimp", "deb:htop", "deb:libreoffice-writer", "deb:code", "deb:vlc", "flatpak:org.mozilla.firefox",
       "flatpak:org.mozilla.firefox.Esr", "flatpak:org.gnome.TextEditor", "aios:agent-os"} <= set(A), sorted(A))
check("libraries, removed packages and hidden .desktop files are not apps",
      not ({"deb:libc6", "deb:libgtk-3-0t64", "deb:removed-pkg", "deb:gimp-helper", "deb:gimp-data", "deb:libncursesw6"}
           & set(A)), sorted(A))
check("the base list is found and read", pub["base_list"]["found"] and pub["base_list"]["count"] == 13, pub["base_list"])
check("names, versions and sizes come from the records",
      A["deb:gimp"]["name"] == "GNU Image Manipulation Program" and A["deb:gimp"]["version"] == "2.10.36-3build3"
      and A["deb:gimp"]["ver"] == "2.10.36" and A["deb:gimp"]["size"] == 21000 * 1024
      and A["flatpak:org.mozilla.firefox"]["version"] == "133.0", A["deb:gimp"])
check("installed by you: apt installs, .deb files and Flatpaks not on the base list",
      all(A[i]["by"] == "you" for i in ("deb:gimp", "deb:htop", "deb:code", "deb:vlc", "flatpak:org.mozilla.firefox",
                                         "flatpak:org.gnome.TextEditor")),
      {i: A[i]["by"] for i in A})
check("came with Svareon: the base list (also with :arch), Flatpaks on it, and Svareon itself",
      all(A[i]["by"] == "system" and A[i]["system"] for i in ("deb:foot", "deb:libreoffice-writer",
                                                              "flatpak:org.mozilla.firefox.Esr", "aios:agent-os")),
      {i: A[i]["by"] for i in A})
srcs = {i: A[i]["source"] for i in A}
check("sources for the filters: Flatpak, apt and .deb file",
      srcs["deb:gimp"] == "apt" and srcs["deb:code"] == ".deb file" and srcs["deb:vlc"] == ".deb file"
      and srcs["flatpak:org.gnome.TextEditor"] == "Flatpak"
      and set(srcs.values()) <= {"Flatpak", "apt", ".deb file", "Svareon"}, srcs)
check("filters: 3 Flatpaks, 2 .deb files", sum(1 for s in srcs.values() if s == "Flatpak") == 3
      and sum(1 for s in srcs.values() if s == ".deb file") == 2, srcs)
check("a Flatpak installed for you only is marked so", A["flatpak:org.gnome.TextEditor"]["scope"] == "user"
      and A["flatpak:org.gnome.TextEditor"]["path"]["full"].startswith("~/.local/share/flatpak/"),
      A["flatpak:org.gnome.TextEditor"]["path"])
check("paths are shown without the record root", all(not x["path"].get("full", "").startswith(FX) for x in pub["apps"]),
      [x["path"].get("full") for x in pub["apps"]])
check("summary counts", pub["summary"]["apps"] == len(pub["apps"]) and pub["summary"]["you"] + pub["summary"]["system"]
      == len(pub["apps"]), pub["summary"])

# the graph: App > Runs as > Files path > Dependencies > Kernel
users, deps, kern = pub["users"], pub["deps"], pub["kernel"]
bad = [(x["id"], c) for x in pub["apps"] for c in x["chains"]
       if len(c) != 4 or c[0] not in users or not (c[1] in deps or c[1] == "self" or c[1].startswith("rt:"))
       or c[2] not in inventory.KERNEL or not isinstance(c[3], (int, float))]
check("graph: every chain is account > dependency > kernel part with a weight", not bad and all(x["chains"] for x in pub["apps"]),
      bad)
check("graph: Flatpaks run sandboxed through their runtime", all(c[0] == "sbx" and c[1].startswith("rt:")
                                                               for c in A["flatpak:org.mozilla.firefox"]["chains"]),
      A["flatpak:org.mozilla.firefox"]["chains"])
check("graph: runtimes are dependencies with names", deps.get("rt:org.freedesktop.Platform/24.08", {}).get("label", "")
      .startswith("Freedesktop"), sorted(deps))
check("graph: GIMP runs as you through GTK 3 to Graphics", ["me", "gtk3", "gfx", 1] in A["deb:gimp"]["chains"],
      A["deb:gimp"]["chains"])
check("graph: VLC (Qt) reaches Sound through PipeWire", ["me", "pipewire", "snd", 1] in A["deb:vlc"]["chains"],
      A["deb:vlc"]["chains"])
check("graph: Firefox's permissions reach Network, Sound and Files", {"net", "snd", "fs", "gfx", "box"} <=
      {c[2] for c in A["flatpak:org.mozilla.firefox"]["chains"]}, A["flatpak:org.mozilla.firefox"]["chains"])
check("graph: a Flatpak with no network permission doesn't reach Network",
      "net" not in {c[2] for c in A["flatpak:org.gnome.TextEditor"]["chains"]}, A["flatpak:org.gnome.TextEditor"]["chains"])
check("kernel parts say which group unlocks them, and which of yours do",
      kern["gfx"]["groups"] == ["video", "render"] and kern["gfx"]["in_groups"] == ["video", "render"]
      and "audio" in kern["snd"]["in_groups"] and kern["net"]["sub"] == "no group needed", {k: kern[k]["in_groups"] for k in kern})
check("the kernel version is read", pub["kernel_version"] == "6.8", pub["kernel_version"])
check("accounts: your groups from /etc/group, sudo yes; the AI agent no sudo",
      "render" in users["me"]["groups"] and users["me"]["sudo"] and not users["agent"]["sudo"], users["me"])

# owners and permissions in plain words
check("permission words: a program", inventory.perm_words(0o100755, False, "root", "root") ==
      "755 · owner root: read, change and run · group root: read and run · everyone else: read and run")
check("permission words: a private folder", inventory.perm_words(0o40700, True, "alex", "alex") ==
      "700 · owner alex: see, add and open files · group alex: nothing · everyone else: nothing")
check("permission words: setuid is said", "setuid" in inventory.perm_words(0o104755, False, "root", "root"))
check("permission words: a settings file", inventory.perm_words(0o100640, False, "root", "adm").endswith(
      "owner root: read and change · group adm: read · everyone else: nothing"))
d = inv.detail("deb:foot")
check("details: the files path with owner, group and permissions in words",
      d and d["paths"] and d["paths"][0]["path"] == "/usr/bin/foot" and d["paths"][0]["perm"].endswith("755")
      and "read and run" in d["paths"][0]["words"], d and d.get("paths"))
check("details: Flatpak permissions as Allowed / No",
      dict((m[0], m[2]) for m in A["flatpak:org.mozilla.firefox"]["flatpak"]["may"]).get("Internet") == "ok"
      and dict((m[0], m[2]) for m in A["flatpak:org.gnome.TextEditor"]["flatpak"]["may"]).get("Internet") == "no",
      A["flatpak:org.mozilla.firefox"]["flatpak"]["may"])
check("details: an unknown app is None", inv.detail("deb:nothing-here") is None)

# Open
check("open: the .desktop Exec without its %-codes", inv.open_argv("deb:vlc")[0] == ["fakeapp-vlc", "--started-from-file"],
      inv.open_argv("deb:vlc"))
check("open: a Flatpak through flatpak run", inv.open_argv("flatpak:org.mozilla.firefox")[0] ==
      ["flatpak", "run", "org.mozilla.firefox"])
check("open: a command-line tool has no window", inv.open_argv("deb:htop")[0] is None and not A["deb:htop"]["can_open"])

# Remove
for i in ("deb:foot", "deb:libreoffice-writer", "flatpak:org.mozilla.firefox.Esr", "aios:agent-os"):
    m, why = inv.remove_task_meta(i)
    check(f"remove: refused for a system app ({i})", m is None and "Svareon" in why and not A[i]["removable"], why)
m, why = inv.remove_task_meta("deb:rm-forbidden")
check("remove: refused when something that came with Svareon needs it", m is None and "need" in why, why)
m, why = inv.remove_task_meta("deb:gimp")
check("remove: a card that names what goes and what stays",
      m and m["card"]["type"] == "system" and m["card"]["what"] == "app_remove" and m["also"] == ["gimp-plugin-extra"]
      and "GTK 3" in m["stays"] and m["plan_command"] == ["deb", "gimp"], m)
check("remove: by the root helper through pkexec (v0.8: no sudo; asks for your password)", inv.remove_argv(["deb", "gimp"]) ==
      "/usr/bin/pkexec /opt/aios/bin/aios-app-remove deb gimp", inv.remove_argv(["deb", "gimp"]))
check("remove: a Flatpak of your own without sudo", inv.remove_argv(["flatpak", "org.gnome.TextEditor", "user"]) ==
      "flatpak uninstall --user -y --noninteractive org.gnome.TextEditor")
m, why = inv.remove_task_meta("flatpak:org.mozilla.firefox")
check("remove: a Flatpak keeps its runtime", m and any("Freedesktop" in s for s in m["stays"]), m and m["stays"])
check("remove: not installed is refused", inv.remove_task_meta("deb:nope")[0] is None)

# the AI models tab, from the model files and the permission map
mo = inv.models(model_dirs=[FX + "/models"], runtime={"draft": True},
                perm={"each_time": ["command.run", "mail.send", "system.change"], "system_models": FX + "/models",
                      "grants": [{"kind": "file.read", "scope": FX + "/home/Documents", "level": "always"}]})
M = by_id(mo["models"])
main = M.get("model:Qwen_Qwen3.5-4B-Q4_K_M.gguf", {})
may = {x[0]: x[2] for x in main.get("may", [])}
check("models: every model file is listed", len(mo["models"]) == 3, sorted(M))
check("models: a chat model's permissions as Allowed / Asks first / No",
      may.get("Read your files") == "ok" and may.get("Run commands") == "ask" and may.get("Send mail or messages") == "ask"
      and may.get("Change settings") == "ask" and may.get("Admin (sudo)") == "no"
      and may.get("Model files and its own keys") == "no", main.get("may"))
check("models: Internet asks first when nothing is allowed always", may.get("Internet") == "ask", main.get("may"))
dr = M.get("model:Qwen3.5-0.8B-Q4_K_M.gguf", {})
check("models: the draft model has no tools", dr.get("role") == "draft" and all(x[2] == "no" for x in dr.get("may", [])),
      dr)
em = M.get("model:all-MiniLM-L6-v2-Q8_0.gguf", {})
check("models: the meaning-search model has no tools", em.get("role") == "meaning search"
      and all(x[2] == "no" for x in em.get("may", [])), em)
check("models: model files are read-only to the agent", all(x["file_rule"].startswith("read-only to the agent")
                                                           for x in mo["models"]), [x["file_rule"] for x in mo["models"]])
check("models: they run as the AI agent through llama.cpp", all(c[0] == "agent" and c[1] == "llama"
                                                               for x in mo["models"] for c in x["chains"]))
check("models: no Remove here (that is in Models)", not any(x["removable"] for x in mo["models"]))

# Export (SBOM)
with tempfile.TemporaryDirectory() as td:
    path, n = inv.export(td, "0.5.0", mo["models"])
    bom = json.load(open(path))
    comps = {c["bom-ref"]: c for c in bom["components"]}
    props = {c["name"]: {p["name"]: p["value"] for p in c.get("properties", [])} for c in bom["components"]}
    check("export: a CycloneDX 1.5 file in the folder", os.path.dirname(path) == td and path.endswith(".cdx.json")
          and bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.5" and n == len(bom["components"]), path)
    check("export: every package with its purl", "pkg:deb/ubuntu/gimp@2.10.36-3build3?arch=amd64" in comps
          and any(r.startswith("pkg:deb/ubuntu/libreoffice-writer@4%3A24.2.7") for r in comps), sorted(comps)[:8])
    check("export: who installed each", props["gimp"]["aios:installed-by"] == "you"
          and props["base-files"]["aios:installed-by"] == "Svareon"
          and props["libgtk-3-0t64"]["aios:installed-by"] in ("Svareon", "dependency"), props.get("gimp"))
    check("export: Flatpaks and AI models are in it", props["org.mozilla.firefox"]["aios:source"] == "Flatpak"
          and sum(1 for c in bom["components"] if c["type"] == "machine-learning-model") == 3)
    check("export: no packages that were removed", "removed-pkg" not in props)

# cache: fast, and a change in the records is seen
check("scan is quick", scan_s < 2.0, scan_s)
t0 = time.time()
inv.public()
check("a second look comes from the cache", time.time() - t0 < 0.2, time.time() - t0)
with tempfile.TemporaryDirectory() as td:
    shutil.copytree(FX + "/root", td + "/root", symlinks=True)
    inv2 = inventory.Inventory(root=td + "/root", home=FX + "/home", user="alex")
    n1 = len(inv2.public()["apps"])
    stp = td + "/root/var/lib/dpkg/status"
    keep = [b for b in open(stp).read().split("\n\n") if "Package: htop" not in b.splitlines()]
    open(stp, "w").write("\n\n".join(keep))
    os.utime(stp, (time.time() + 5, time.time() + 5))
    inv2.invalidate()
    n2 = len(inv2.public()["apps"])
    check("a change in the dpkg records is seen", n2 == n1 - 1, (n1, n2))
    # no base list (an older install): Essential and required packages still count as Svareon's
    os.remove(td + "/root/opt/aios/base-packages.txt")
    inv3 = inventory.Inventory(root=td + "/root", home=FX + "/home", user="alex")
    p3 = inv3.public()
    A3 = by_id(p3["apps"])
    check("without the base list: a fallback, and the user's apps still show as theirs",
          not p3["base_list"]["found"] and A3["deb:gimp"]["by"] == "you" and A3["aios:agent-os"]["by"] == "system",
          {i: A3[i]["by"] for i in A3})

# the curated apps for "Get apps" (GET /api/apps/catalogue): what the service lists, matched with the records
class _StubSvc:
    lock = __import__("threading").Lock()
    tasks = {}

    def apps(self):
        return [{"id": "terminal", "name": "Terminal", "detail": "foot", "installed": True, "can_install": False},
                {"id": "firefox", "name": "Firefox", "detail": "Web browser", "installed": False, "can_install": True},
                {"id": "calc", "name": "Calc", "detail": "LibreOffice spreadsheets", "installed": False, "can_install": False}]


CURATED = [{"id": "terminal"}, {"id": "firefox", "flatpak": "org.mozilla.firefox"}, {"id": "calc"}]
cat = by_id(inventory.catalogue(_StubSvc(), inv, CURATED)["apps"])
check("catalogue: a Flatpak the records show installed counts as installed, with its inventory id",
      cat["firefox"]["installed"] and not cat["firefox"]["can_install"] and cat["firefox"]["inv_id"] == "flatpak:org.mozilla.firefox",
      cat["firefox"])
with tempfile.TemporaryDirectory() as td:
    shutil.copytree(FX + "/root", td + "/root", symlinks=True)
    shutil.rmtree(td + "/root/var/lib/flatpak/app/org.mozilla.firefox")
    inv4 = inventory.Inventory(root=td + "/root", home=FX + "/home", user="alex")
    c4 = inventory.catalogue(_StubSvc(), inv4, CURATED)
    C4 = by_id(c4["apps"])
    check("catalogue: not installed and on Flathub -> can be installed (the ref is given)",
          not C4["firefox"]["installed"] and C4["firefox"]["can_install"] and C4["firefox"]["flatpak"] == "org.mozilla.firefox"
          and C4["firefox"]["source"] == "Flathub", C4["firefox"])
    check("catalogue: not installed and not on Flathub -> can't be installed; installed ones say so",
          not C4["calc"]["installed"] and not C4["calc"]["can_install"] and C4["terminal"]["installed"]
          and C4["terminal"]["source"] == "Comes with Svareon", c4)
    check("catalogue: counts of what's missing and what can be installed", c4["not_installed"] == 2 and c4["can_install"] == 1, c4)
    _t = type("T", (), {"kind": "install", "status": "needs_you", "id": "t1", "meta": {"app": "Firefox"}})()
    _s = _StubSvc()
    _s.tasks = {"t1": _t}
    C5 = by_id(inventory.catalogue(_s, inv4, CURATED)["apps"])
    check("catalogue: an install that waits for the OK is shown with its task", C5["firefox"]["installing"] == "needs_you"
          and C5["firefox"]["task"] == "t1", C5["firefox"])

# ------------------------------------------------------------------ part 2: the service
if a.base:
    B, T = a.base, a.tmp
    S = os.path.join(T, "state")

    def call(method, path, body=None, token=True):
        data = json.dumps(body).encode() if body is not None else (b"{}" if method == "POST" else None)
        hd = {"Content-Type": "application/json"}
        if token:
            hd["X-AIOS-Token"] = TOKEN
        req = urllib.request.Request(B + path, data=data, method=method, headers=hd)
        try:
            with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
                b = r.read()
                return json.loads(b) if b.strip() else {}
        except urllib.error.HTTPError as e:
            try:
                return {"_code": e.code, **json.loads(e.read() or b"{}")}
            except ValueError:
                return {"_code": e.code}

    def wait(pred, secs=20):
        end = time.time() + secs * SCALE
        while time.time() < end:
            v = pred()
            if v:
                return v
            time.sleep(0.3)
        return None

    def pending_for(task):
        st = call("GET", "/api/state")
        return next((p for p in st.get("pending", []) if p.get("task") == task), None)

    def task_of(tid):
        return call("GET", f"/api/tasks/{tid}")

    def task_done(tid):
        t = task_of(tid)
        t = t.get("task", t)
        return t if t.get("status") in ("done", "failed", "stopped") else None

    r = call("GET", "/api/apps", token=False)
    check("http: the list needs the token", r.get("_code") == 401, r)
    t0 = time.time()
    L = call("GET", "/api/apps")
    first = time.time() - t0
    LA = by_id(L.get("apps", []))
    check("http: GET /api/apps lists the apps from the records", {"deb:gimp", "deb:vlc", "flatpak:org.mozilla.firefox",
                                                                 "flatpak:org.gnome.TextEditor"} <= set(LA), sorted(LA))
    check("http: each entry keeps installed and detail (older callers)", all(x.get("installed") and "detail" in x
                                                                             for x in L.get("apps", [])))
    t0 = time.time()
    call("GET", "/api/apps")
    check("http: quick, and quicker the second time", first < 3 * SCALE and time.time() - t0 < 0.5 * SCALE,
          (first, time.time() - t0))
    D = call("GET", "/api/apps/deb:gimp")
    check("http: details with file paths, owners and permissions", D.get("id") == "deb:gimp" and D.get("paths")
          and D["paths"][0].get("words") and D.get("remove", {}).get("ok"), D)
    check("http: details of an unknown app is 404", call("GET", "/api/apps/deb:no-such-app").get("_code") == 404)
    check("http: a bad id is 404", call("GET", "/api/apps/..%2Fetc").get("_code") == 404)

    # the AI models tab
    MO = call("GET", "/api/apps/models")
    MM = MO.get("models", [])
    mains = [x for x in MM if x.get("role") in ("main", "chat")]
    check("http: the models tab lists the model library", len([x for x in MM if x["source"] == "On this PC"]) >= 2, MM)
    check("http: a chat model may not use sudo or open model files", mains and all(
        dict((y[0], y[2]) for y in x["may"]).get("Admin (sudo)") == "no"
        and dict((y[0], y[2]) for y in x["may"]).get("Model files and its own keys") == "no"
        and dict((y[0], y[2]) for y in x["may"]).get("Run commands") == "ask" for x in mains), mains)
    check("http: a draft model, if any, has no tools", all(all(y[2] == "no" for y in x["may"])
                                                           for x in MM if x.get("role") == "draft"))
    check("http: model files are read-only to the agent", MM and all(x["file_rule"].startswith("read-only")
                                                                     for x in MM if x["source"] == "On this PC"))

    # Open
    r = call("POST", "/api/apps/deb:vlc/open")
    check("http: Open starts the app", r.get("opened") == "deb:vlc" and wait(lambda: os.path.exists(S + "/vlc-args"), 5)
          and "--started-from-file" in open(S + "/vlc-args").read(), r)
    r = call("POST", "/api/apps/deb:htop/open")
    check("http: Open refuses a tool with no window", r.get("_code") == 400 and "terminal" in r.get("error", ""), r)

    # Remove: refused for system apps, and only after the card's OK for the others
    for i in ("deb:foot", "flatpak:org.mozilla.firefox.Esr", "aios:agent-os"):
        r = call("POST", f"/api/apps/{i}/remove")
        check(f"http: Remove is refused for a system app ({i})", r.get("_code") == 403 and r.get("refused"), r)
    r = call("POST", "/api/apps/deb:rm-forbidden/remove")
    check("http: Remove is refused when Svareon needs the package", r.get("_code") == 403, r)
    check("http: nothing was removed so far", not os.path.exists(S + "/removed"))

    r = call("POST", "/api/apps/deb:gimp/remove")
    tid = r.get("task", "")
    check("http: Remove creates a task that asks first", tid and r.get("asks_first") and r.get("card", {}).get("what")
          == "app_remove", r)
    pq = wait(lambda: pending_for(tid))
    check("http: the card waits for you", pq and pq.get("card", {}).get("type") == "system"
          and pq["card"].get("what") == "app_remove" and pq.get("kind") == "system.change", pq)
    time.sleep(1.0)
    check("http: nothing happens before the OK", not os.path.exists(S + "/removed")
          and "deb:gimp" in by_id(call("GET", "/api/apps").get("apps", [])))
    if pq:
        call("POST", f"/api/tasks/{tid}/decide", {"request": pq["id"], "decision": "deny"})
    t = wait(lambda: task_done(tid))
    check("http: Not now leaves it", t and t.get("status") == "done" and not os.path.exists(S + "/removed")
          and "left as it was" in (t.get("output") or ""), t)

    r = call("POST", "/api/apps/deb:gimp/remove")
    tid = r.get("task", "")
    pq = wait(lambda: pending_for(tid))
    if pq:
        call("POST", f"/api/tasks/{tid}/decide", {"request": pq["id"], "decision": "once"})
    t = wait(lambda: task_done(tid), 30)
    log = open(S + "/removed").read() if os.path.exists(S + "/removed") else ""
    check("http: after the OK the helper removes it", t and t.get("status") == "done" and log.strip() == "deb gimp", (t, log))
    L2 = by_id(call("GET", "/api/apps").get("apps", []))
    check("http: the list no longer has it", "deb:gimp" not in L2 and "deb:vlc" in L2, sorted(L2))
    acts = call("GET", "/api/actions")
    rows = acts.get("actions", acts if isinstance(acts, list) else [])
    check("http: the removal is in the action log", any(x.get("kind") == "app.remove" for x in rows)
          if isinstance(rows, list) else False, str(acts)[:300])

    # Export
    r = call("POST", "/api/apps/export")
    p = r.get("path", "")
    ok = bool(p) and os.path.isfile(p) and p.startswith(os.path.join(T, "home", "Documents") + "/")
    bom = json.load(open(p)) if ok else {}
    check("http: Export writes the list to ~/Documents and says where", ok and r.get("shown", "").startswith("~/Documents/")
          and r.get("components") == len(bom.get("components", [])), r)
    check("http: the export holds packages, Flatpaks and models", bom.get("bomFormat") == "CycloneDX"
          and any(c["type"] == "machine-learning-model" for c in bom.get("components", []))
          and any(c.get("name") == "org.mozilla.firefox" for c in bom.get("components", []))
          and not any(c.get("name") == "gimp" for c in bom.get("components", [])), str(bom)[:300])

    # Get apps: the curated list, and installing from Flathub through POST /api/launch (a card on the Desk first)
    c = call("GET", "/api/apps/catalogue")
    C = by_id(c.get("apps", []))
    check("http: GET /api/apps/catalogue lists the curated apps (v0.4's list)",
          {"terminal", "files", "writer", "calc", "firefox"} <= set(C) and "not_installed" in c, c)
    check("http: the catalogue needs the token", call("GET", "/api/apps/catalogue", token=False).get("_code") == 401)
    pth = os.pathsep.join([os.path.join(T, "bin"), "/usr/bin", "/bin"])
    exp = {"terminal": bool(shutil.which("foot", path=pth)), "writer": bool(shutil.which("libreoffice", path=pth))}
    check("http: installed or not follows the computer (commands on PATH, Flatpaks in the records)",
          C["terminal"]["installed"] == exp["terminal"] and C["writer"]["installed"] == exp["writer"]
          and C["firefox"]["installed"] and C["firefox"]["inv_id"] == "flatpak:org.mozilla.firefox", (C, exp))
    check("http: only Flathub apps can be installed", not C["terminal"]["can_install"] and not C["calc"]["can_install"], C)
    # the fixture's Firefox is only in the copied records, so the service's own check (flatpak info) doesn't find it:
    # launching it takes the install path, which is what the Get apps button calls
    r = call("POST", "/api/launch", {"app": "firefox"})
    tid = r.get("task", "")
    check("http: Install from Flathub starts a task that asks first", r.get("installing") is True and tid, r)
    pq = wait(lambda: pending_for(tid))
    check("http: the install waits for your OK (an app.install card)", pq and pq.get("kind") == "app.install"
          and "Flathub" in (pq.get("why", "") + pq.get("scope", "") + json.dumps(pq)), pq)
    r2 = call("POST", "/api/launch", {"app": "firefox"})
    check("http: pressing Install again doesn't ask twice", r2.get("installing") and r2.get("already") and r2.get("task") == tid, r2)
    C6 = by_id(call("GET", "/api/apps/catalogue").get("apps", []))
    check("http: the catalogue says the install waits on the Desk", C6["firefox"]["installing"] == "needs_you"
          and C6["firefox"]["task"] == tid, C6["firefox"])
    if pq:
        call("POST", f"/api/tasks/{tid}/decide", {"request": pq["id"], "decision": "deny"})
    t = wait(lambda: task_done(tid), 30)
    check("http: saying no installs nothing", t and "not installed" in (t.get("output") or ""), t)
    C7 = by_id(call("GET", "/api/apps/catalogue").get("apps", []))
    check("http: after the no, nothing waits any more", C7["firefox"]["installing"] == "", C7["firefox"])
    r3 = call("POST", "/api/launch", {"app": "nosuchapp"})
    check("http: an unknown app is refused", r3.get("_code") in (400, 404), r3)

print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
