"""v0.8 safety (idea 1 of the v0.8 plan): grants in the locked store, and endpoints only the desk may call.

Grants. Before 0.8 an "Always" OK was a row in the service's own database, MCP tools set to "run without asking" and APIs
allowed to make changes were lines in connections.json, and all three files belong to the `aios` account that the
service and every app run as. Now they live in the locked store (guardstore area "grants", written only by
aios-guard-save through pkexec, so every new Always OK asks for the computer password):

  {"always":    [{"id", "kind", "scope", "created", "task_title", "model"}],
   "mcp_task":  ["<server id>/<tool name>", ...],      tools that run for tasks without asking
   "api_write": ["<api id>", ...]}                     APIs the AI may change things through

Reading stays fast (guardstore caches by file time). The service's own copies can only make things stricter:
  - an "always" row in the database is never used;
  - a tool set to "task" in connections.json runs without asking only if the locked store says so too;
  - an API marked allow_write in connections.json may write only if the locked store says so too.
Taking an OK back needs no password: its id goes into the database setting "grants_revoked" (tightening only).

On the first start of 0.8, old Always rows and loosened tools and APIs are switched off and listed under "Kept from
before" (GET /api/grants). You keep the ones you want with one password save (POST /api/grants/keep-old).

Desk only. The settings and permission endpoints (DESK_ONLY) answer only calls that carry the desk's own key for this
start (header X-AIOS-Desk; file aios-desk-key next to the service's key, mode 0600) and, on a real computer, only when
the program on the other end of the connection is the desk itself (/usr/lib/qt6/bin/qml running
/opt/aios/taskdesk/main.qml). The `ai` command, Super+Esc (Stop), the AI's tools, its sandboxed commands (which see
neither key) and connectors are refused, and every refusal is logged on the Safety page.

Tests (AIOS_TEST_MODE=1): the desk key is checked only when AIOS_DESK_KEY_FILE names its file, and the program check is
off (tests aren't the desk), so the older suites run unchanged.

Licensed under the Apache License, Version 2.0.
"""
import hmac
import json
import os
import re
import secrets
import threading
import time
import traceback
import uuid

import account
import guardstore

DESK_HEADER = "X-AIOS-Desk"
DESK_QML = "/opt/aios/taskdesk/main.qml"
DESK_EXES = ("/usr/lib/qt6/bin/qml", "/usr/bin/qml6", "/usr/bin/qml")

# Endpoints that change settings or permissions: any method but GET needs the desk.
DESK_ONLY = re.compile(
    r"^/api/(settings|you(/.*)?|policies(/.*)?|guard(/.*)?|access/revoke|"
    r"safety/(permission|resume|blocked/[^/]+/allow)|commands/rules(/.*)?|allapps/.*|"
    r"connections(/.*)?|connectors/.*|git/.*|mail/accounts(/.*)?|cloud/(key|model)|"
    r"phone(/.*)?|telegram(/.*)?|totp/.*|install|storage/setup|network/.*|timezone|gpu/install|power|"
    r"models/(use|use_small|speedcheck)|skills/(?!wizard$|try$)[a-z0-9-]+|system|display(/.*)?|addons(/.*)?|"
    r"account/password|grants(/.*)?|desk/hello|"
    # v0.8.2: memory notes: which are always given to the AI, and pinning, are set only from the desk
    r"memory(/\d+|/consolidate)?|notes/(note|rename))$")
# GET calls that only the desk may make too
DESK_ONLY_GET = re.compile(r"^/api/desk/hello$")
DECIDE = re.compile(r"^/api/tasks/[0-9a-f]+/decide$")

_refusals = {}          # path -> last time a refusal was logged (one line per path per 10 s)
_rlock = threading.Lock()


def _testing():
    return os.environ.get("AIOS_TEST_MODE") == "1" and not os.environ.get("INVOCATION_ID")


# ---------------------------------------------------------------- the desk's key
def key_path(token_file):
    """Where the desk's key for this start is kept: AIOS_DESK_KEY_FILE in tests, else next to the service's key."""
    if _testing() and os.environ.get("AIOS_DESK_KEY_FILE"):
        return os.environ["AIOS_DESK_KEY_FILE"]
    return os.path.join(os.path.dirname(token_file), "aios-desk-key")


def enforced():
    """The desk check is always on, except in tests that didn't ask for it."""
    return not _testing() or bool(os.environ.get("AIOS_DESK_KEY_FILE"))


def peer_checked():
    """The program on the other end must be the desk: on a real computer only (tests aren't the desk)."""
    return not _testing()


def make_key(path):
    key = secrets.token_urlsafe(32)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".new"
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key)
    os.replace(tmp, path)
    return key


# ---------------------------------------------------------------- who is on the other end
def _port(hexaddr):
    return int(hexaddr.rsplit(":", 1)[1], 16)


def socket_inode(client_port, server_port, net="/proc/net"):
    """The inode of the client's end of a loopback TCP connection (0 if not found)."""
    for name in ("tcp", "tcp6"):
        try:
            with open(os.path.join(net, name), encoding="ascii") as f:
                lines = f.read().splitlines()[1:]
        except OSError:
            continue
        for ln in lines:
            parts = ln.split()
            if len(parts) < 10:
                continue
            try:
                if _port(parts[1]) == client_port and _port(parts[2]) == server_port:
                    return int(parts[9])
            except ValueError:
                continue
    return 0


def pid_of_inode(inode, proc="/proc"):
    """The process (of this account) that holds the socket, or 0."""
    if not inode:
        return 0
    target = f"socket:[{inode}]"
    me = os.getuid()
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return 0
    for pid in pids:
        d = os.path.join(proc, pid)
        try:
            if os.stat(d).st_uid != me or int(pid) == os.getpid():
                continue
            for fd in os.listdir(os.path.join(d, "fd")):
                try:
                    if os.readlink(os.path.join(d, "fd", fd)) == target:
                        return int(pid)
                except OSError:
                    continue
        except (OSError, ValueError):
            continue
    return 0


def is_desk_process(pid, proc="/proc", exes=DESK_EXES, qml=DESK_QML):
    try:
        exe = os.path.realpath(os.readlink(os.path.join(proc, str(pid), "exe")))
        with open(os.path.join(proc, str(pid), "cmdline"), "rb") as f:
            argv = [a.decode(errors="replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return False
    real = {os.path.realpath(e) for e in exes}
    return exe in real and len(argv) >= 2 and qml in argv[1:3]


def peer(handler, server_port):
    """(pid, is_desk) of the program that opened this connection; pid 0 when it can't be found. Kept per connection."""
    c = getattr(handler, "_sec08_peer", None)
    if c is not None:
        return c
    try:
        cport = int(handler.client_address[1])
    except (TypeError, ValueError, IndexError, AttributeError):
        cport = 0
    pid = pid_of_inode(socket_inode(cport, int(server_port))) if cport else 0
    c = (pid, is_desk_process(pid) if pid else False)
    handler._sec08_peer = c
    return c


# ---------------------------------------------------------------- the gate
def needs_desk(method, p, body):
    if method == "GET":
        return bool(DESK_ONLY_GET.match(p))
    if DESK_ONLY.match(p):
        return True
    if method == "POST" and DECIDE.match(p):
        # An "Always" answer can only come from the desk (task and once may come from the `ai` command).
        try:
            return str((body() or {}).get("decision") or "") == "always"
        except Exception:  # noqa: BLE001
            return True
    return False


def _log_refusal(svc, p, why, who):
    now = time.time()
    with _rlock:
        if now - _refusals.get(p, 0) < 10:
            return
        _refusals[p] = now
    try:
        svc.safety.blocked(None, "guard", "A program tried to change a setting",
                           f"Something other than the desk called {p} ({why}). Only the desk may change settings and "
                           "permissions, so it was refused and nothing changed.", "Show the call", f"{who}\n{p}",
                           source="Another program", topic="change your settings")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    try:
        svc.actions.add(None, "guard.blocked", f"Refused a settings call from outside the desk: {p}"[:300], f"{why}; {who}",
                        how="refused (desk only)")
    except Exception:  # noqa: BLE001
        traceback.print_exc()


def gate(svc, handler, method, p, body):
    """None when the call may go on, else (code, answer). Called after the service's own key was checked."""
    g = getattr(svc, "sec08", None)
    if g is None or not enforced() or not needs_desk(method, p, body):
        return None
    sent = (handler.headers.get(DESK_HEADER) or "").encode()
    if not g.key or not hmac.compare_digest(sent, g.key.encode()):
        _log_refusal(svc, p, "no desk key" if not sent else "wrong desk key", "")
        return 403, {"error": "Only the desk can change settings and permissions.", "desk_only": True}
    if peer_checked():
        pid, desk = peer(handler, g.port)
        if pid and not desk:
            exe = ""
            try:
                exe = os.readlink(f"/proc/{pid}/exe")
            except OSError:
                pass
            _log_refusal(svc, p, "the desk's key, but not from the desk", f"program: {exe or 'unknown'} (pid {pid})")
            return 403, {"error": "Only the desk can change settings and permissions.", "desk_only": True}
        if not pid and not g.peer_unknown_logged:
            g.peer_unknown_logged = True
            svc.actions.add(None, "guard.note", "Couldn't see which program called a desk-only setting; the desk's key "
                            "was right, so it was allowed", p, how="desk key")
    return None


# ---------------------------------------------------------------- grants in the locked store
def _norm_entry(e):
    if not isinstance(e, dict):
        return None
    kind, scope = str(e.get("kind") or ""), str(e.get("scope") or "")
    if not kind or not scope or len(scope) > 4000:
        return None
    return {"id": str(e.get("id") or uuid.uuid4().hex[:10])[:20], "kind": kind[:40], "scope": scope,
            "created": float(e.get("created") or 0), "task_title": str(e.get("task_title") or "")[:120],
            "model": str(e.get("model") or "")[:80]}


class Grants:
    """The locked "grants" area, read with the service's revocations taken off."""

    def __init__(self, svc, gs):
        self.svc = svc
        self.gs = gs
        self.s = svc.store

    def data(self):
        d = self.gs.read("grants") or {}
        out = {"always": [], "mcp_task": [], "api_write": []}
        for e in d.get("always") or []:
            n = _norm_entry(e)
            if n:
                out["always"].append(n)
        out["mcp_task"] = [str(x) for x in (d.get("mcp_task") or []) if isinstance(x, str)][:500]
        out["api_write"] = [str(x) for x in (d.get("api_write") or []) if isinstance(x, str)][:500]
        return out

    def revoked(self):
        r = self.s.setting("grants_revoked", [])
        return set(r) if isinstance(r, list) else set()

    def always(self):
        rv = self.revoked()
        return [e for e in self.data()["always"] if e["id"] not in rv]

    def allowed(self, key, area):
        return key in set(self.data()[area]) and key not in self.revoked()

    def save(self, change, what):
        """Read, change and save the locked copy (asks for the password; GuardError when nothing was saved). Revoked
        entries are dropped from the locked copy at the same time."""
        d = self.data()
        rv = self.revoked()
        d["always"] = [e for e in d["always"] if e["id"] not in rv]
        d["mcp_task"] = [k for k in d["mcp_task"] if k not in rv]
        d["api_write"] = [k for k in d["api_write"] if k not in rv]
        change(d)
        saved = self.gs.write("grants", d, what)
        left = rv - {e["id"] for e in d["always"]} - set(d["mcp_task"]) - set(d["api_write"])
        if left != rv:
            self.s.set_setting("grants_revoked", sorted(left))
        return saved

    def revoke(self, key):
        rv = self.revoked()
        rv.add(key)
        self.s.set_setting("grants_revoked", sorted(rv))

    def unrevoke(self, keys):
        rv = self.revoked() - set(keys)
        self.s.set_setting("grants_revoked", sorted(rv))


def _install_broker(svc, grants):
    b = svc.broker
    s = svc.store
    orig_grant, orig_revoke, orig_active, orig_use = b.grant, b.revoke, b.active, b.use

    def match(g, kind, scope):
        if kind.startswith("file"):
            gs_ = str(g["scope"]).rstrip("/")
            p = b.norm(scope)
            return p == gs_ or p.startswith(gs_ + "/")
        return g["scope"] == scope

    def find(task_id, kind, scope):
        # The database's own rows count only for this task or once; an "always" row there is never used.
        for g in s.q("SELECT * FROM grants WHERE active=1 AND kind=? AND level IN ('task','once')", (kind,)):
            if g["task_id"] != task_id:
                continue
            if match(g, kind, scope):
                return g
        for e in grants.always():
            if e["kind"] == kind and match(e, kind, scope):
                return dict(e, level="always", locked=True, task_id="", uses=0, active=1)
        return None

    def use(g):
        if g.get("locked"):
            return None
        return orig_use(g)

    def grant(task, kind, scope, level):
        if level != "always":
            return orig_grant(task, kind, scope, level)
        if kind.startswith("file"):
            scope = b.norm(scope)
            scope = scope if os.path.isdir(scope) else os.path.dirname(scope)
        e = {"id": uuid.uuid4().hex[:10], "kind": kind, "scope": scope, "created": time.time(),
             "task_title": (getattr(task, "title", "") or "")[:120],
             "model": getattr(task, "model", "") or svc.runtime.model_name()}
        try:
            grants.save(lambda d: d["always"].append(e), f"Always OK: {kind} {scope}"[:200])
        except guardstore.GuardError as ex:
            # Nothing was kept as Always: the OK still counts for this task, as the person did say yes.
            try:
                task.step(f"Not kept as Always ({ex}). It is OK for this task only.")
            except Exception:  # noqa: BLE001
                pass
            return orig_grant(task, kind, scope, "task")
        svc.actions.add(task, "access.grant", f"OK given as Always: {kind} {scope}"[:300],
                        f"grant id {e['id']} (kept in the locked store)", how="you (Always, with your password)")
        return dict(e, level="always", locked=True, task_id=getattr(task, "id", ""), uses=0, active=1)

    def revoke(gid):
        gid = str(gid or "")
        for e in grants.always():
            if e["id"] == gid:
                grants.revoke(gid)
                s.log("", "access.revoke", f"{e['kind']} {e['scope']}", "revoked by you")
                svc.actions.add(None, "access.revoke", f"Took back an OK (always): {e['kind']} {e['scope']}"[:300],
                                f"grant id {gid}", how="you (Access page)")
                return True
        row = s.q("SELECT level FROM grants WHERE id=?", (gid,), one=True)
        if row and row["level"] == "always":
            s.x("UPDATE grants SET active=0 WHERE id=?", (gid,))
            return True
        return orig_revoke(gid)

    def active():
        rows = [g for g in orig_active() if g.get("level") != "always"]
        for e in grants.always():
            rows.append(dict(e, level="always", locked=True, task_id="", task_status="ended", standing=False,
                             open_task=False, uses=0, active=1))
        rows.sort(key=lambda g: -(float(g.get("created") or 0)))
        return rows

    b.find, b.use, b.grant, b.revoke, b.active = find, use, grant, revoke, active


def _install_registry(svc, grants):
    """MCP tools that run without asking and APIs allowed to change things count only with the locked store's say-so."""
    reg = getattr(svc, "conns", None)
    if reg is None:
        return

    def clamp():
        d = grants.data()
        rv = grants.revoked()
        mt = set(d["mcp_task"]) - rv
        aw = set(d["api_write"]) - rv
        with reg.lock:
            for srv in reg.data.get("mcp", []):
                for t in srv.get("tools", []):
                    if t.get("mode") == "task" and f"{srv['id']}/{t['name']}" not in mt:
                        t["mode"] = "ask"
                        srv.setdefault("modes", {})[t["name"]] = "ask"
                for name, m in list((srv.get("modes") or {}).items()):
                    if m == "task" and f"{srv['id']}/{name}" not in mt:
                        srv["modes"][name] = "ask"
            for a in reg.data.get("apis", []):
                if a.get("allow_write") and a["id"] not in aw:
                    a["allow_write"] = False

    def wrap(name, before=True):
        f = getattr(reg, name)

        def w(*a, **k):
            if before:
                clamp()
            r = f(*a, **k)
            clamp()
            return r
        setattr(reg, name, w)

    for n in ("server", "tool_defs", "public", "api", "apis_public", "refresh", "set_enabled"):
        wrap(n)
    orig_mode, orig_update, orig_add_api = reg.set_mode, reg.update_api, reg.add_api

    def set_mode(sid, tool, mode):
        key = f"{sid}/{tool}"
        if mode == "task" and not grants.allowed(key, "mcp_task"):
            srv = reg.server(sid)
            t = next((x for x in (srv or {}).get("tools", []) if x["name"] == tool), None)
            if not srv or not t:
                raise ValueError("No such server or tool.")
            if t.get("flag") or t.get("risky"):
                return orig_mode(sid, tool, mode)          # refused there with its own words
            grants.unrevoke([key])

            def add(d):
                if key not in d["mcp_task"]:
                    d["mcp_task"].append(key)
            grants.save(add, f"Let {srv['name']}: {tool} run for tasks without asking"[:200])
        elif mode != "task":
            if grants.allowed(key, "mcp_task"):
                grants.revoke(key)
        return orig_mode(sid, tool, mode)

    def update_api(aid, allow_write=None, enabled=None):
        if allow_write and not grants.allowed(aid, "api_write"):
            a = reg.api(aid)
            if not a:
                raise ValueError("No such API.")
            grants.unrevoke([aid])

            def add(d):
                if aid not in d["api_write"]:
                    d["api_write"].append(aid)
            grants.save(add, f"Let the AI make changes through the API {a['name']}"[:200])
        elif allow_write is not None and not allow_write and grants.allowed(aid, "api_write"):
            grants.revoke(aid)
        r = orig_update(aid, allow_write, enabled)
        clamp()
        return r

    def add_api(name, base, header="", key="", allow_write=False):
        a = orig_add_api(name, base, header, key, False)
        if allow_write:
            try:
                a = update_api(a["id"], True, None)
            except guardstore.GuardError as e:
                a = dict(a, problem=f"Added as read only: {e}")
        return a

    reg.set_mode, reg.update_api, reg.add_api = set_mode, update_api, add_api
    svc._sec08_clamp = clamp


# ---------------------------------------------------------------- moving the old grants (first start of 0.8)
def migrate(svc, grants):
    """Old Always rows, tools set to run without asking and APIs allowed to change things are switched off and listed
    for the person to keep (with one password save). Returns how many were moved."""
    s = svc.store
    if s.setting("sec08_migrated", False):
        # Later starts: an "always" row that appeared in the database is never used; switch it off and say so.
        n = s.q("SELECT COUNT(*) AS n FROM grants WHERE active=1 AND level='always'", one=True)["n"]
        if n:
            s.x("UPDATE grants SET active=0 WHERE active=1 AND level='always'")
            svc.actions.add(None, "guard.untrusted", f"Ignored {n} Always OK(s) found in the service's own database",
                            "Always OKs are kept only in the locked store since Svareon 0.8.", how="refused (locked store)")
        return 0
    pending = []
    for g in s.q("SELECT * FROM grants WHERE active=1 AND level='always' ORDER BY created"):
        t = svc.tasks.get(g["task_id"]) if hasattr(svc, "tasks") else None
        pending.append({"type": "always", "id": g["id"], "kind": g["kind"], "scope": g["scope"],
                        "created": g["created"], "task_title": (t.title if t else "")[:120], "model": g.get("model") or ""})
    s.x("UPDATE grants SET active=0 WHERE active=1 AND level='always'")
    reg = getattr(svc, "conns", None)
    if reg is not None:
        d = grants.data()
        with reg.lock:
            for srv in reg.data.get("mcp", []):
                for t in srv.get("tools", []):
                    key = f"{srv['id']}/{t['name']}"
                    if t.get("mode") == "task" and key not in d["mcp_task"]:
                        pending.append({"type": "mcp", "key": key, "kind": "mcp.call", "scope": f"{srv['name']}: {t['name']}"})
            for a in reg.data.get("apis", []):
                if a.get("allow_write") and a["id"] not in d["api_write"]:
                    pending.append({"type": "api", "key": a["id"], "kind": "api.write", "scope": a["name"]})
    s.set_setting("sec08_pending", pending)
    s.set_setting("sec08_migrated", True)
    if pending:
        svc.actions.add(None, "access.moved", f"Moved {len(pending)} Always OK(s) from before 0.8 out of use",
                        "They were kept where the AI's own account could change them. Keep the ones you want on the "
                        "Access page; that asks for your password once.", how="Svareon 0.8 upgrade")
    return len(pending)


def pending(svc):
    p = svc.store.setting("sec08_pending", [])
    return [x for x in p if isinstance(x, dict) and x.get("type") in ("always", "mcp", "api")] if isinstance(p, list) else []


def keep_old(svc, grants, ids):
    """Keep the chosen old grants with one password save. ids: the "id"/"key" of each, or None for all."""
    pend = pending(svc)
    pick = [x for x in pend if ids is None or (x.get("id") or x.get("key")) in ids]
    if not pick:
        return 400, {"error": "Nothing to keep."}

    def add(d):
        have = {(e["kind"], e["scope"]) for e in d["always"]}
        for x in pick:
            if x["type"] == "always" and (x["kind"], x["scope"]) not in have:
                n = _norm_entry(dict(x, id=uuid.uuid4().hex[:10]))
                if n:
                    d["always"].append(n)
            elif x["type"] == "mcp" and x["key"] not in d["mcp_task"]:
                d["mcp_task"].append(x["key"])
            elif x["type"] == "api" and x["key"] not in d["api_write"]:
                d["api_write"].append(x["key"])
    grants.unrevoke([x.get("key") for x in pick if x.get("key")])
    grants.save(add, f"Kept {len(pick)} Always OK(s) from before Svareon 0.8")
    left = [x for x in pend if x not in pick]
    svc.store.set_setting("sec08_pending", left)
    reg = getattr(svc, "conns", None)
    if reg is not None:
        with reg.lock:
            for x in pick:
                if x["type"] == "mcp":
                    sid, tool = x["key"].split("/", 1)
                    srv = next((v for v in reg.data.get("mcp", []) if v["id"] == sid), None)
                    for t in (srv or {}).get("tools", []):
                        if t["name"] == tool and not t.get("risky") and not t.get("flag"):
                            t["mode"] = srv.setdefault("modes", {})[tool] = "task"
                if x["type"] == "api":
                    for a in reg.data.get("apis", []):
                        if a["id"] == x["key"]:
                            a["allow_write"] = True
        reg.save()
    svc.actions.add(None, "access.grant", f"Kept {len(pick)} Always OK(s) from before 0.8", "", how="you (with your password)")
    return 200, {"kept": len(pick), "pending": left}


# ---------------------------------------------------------------- setting up
class State:
    def __init__(self, key, port, path):
        self.key = key
        self.port = port
        self.path = path
        self.peer_unknown_logged = False


def install(svc, token_path, api_port):
    """Called once from Service.__init__, after secflow.install (which sets svc.guardstore)."""
    gs = svc.guardstore
    path = key_path(token_path())
    key = ""
    try:
        key = make_key(path)
    except OSError:
        traceback.print_exc()
    svc.sec08 = State(key, api_port, path)
    pr = getattr(svc, "protect", None)
    if pr is not None and isinstance(getattr(pr, "extra", None), list):
        pr.extra += [x for x in (path, path + ".new") if x not in pr.extra]
    svc.grants = Grants(svc, gs)
    _install_broker(svc, svc.grants)
    _install_registry(svc, svc.grants)
    try:
        migrate(svc, svc.grants)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    if getattr(svc, "_sec08_clamp", None):
        svc._sec08_clamp()
    return svc.sec08


def protected_paths(token_file):
    """Places the AI's file tools never touch (added to aiosd.protected_paths)."""
    p = key_path(token_file)
    return [p, p + ".new"]


# ---------------------------------------------------------------- routes
def handle(svc, method, p, body):
    """(code, answer) for the v0.8 routes, or None."""
    try:
        if p == "/api/account" and method == "GET":
            return 200, account.state()
        if p == "/api/account/password" and method == "POST":
            b = body()
            code, ans = account.set_first(b.get("password"), b.get("again"))
            if code == 200:
                svc.actions.add(None, "account.password", "Your computer password was chosen", "", how="you (Welcome)")
            return code, ans
        if p == "/api/desk/hello" and method == "GET":
            return 200, {"desk": True, "account": account.state()}
        if p == "/api/grants" and method == "GET":
            g = svc.grants
            return 200, {"always": g.always(), "mcp_task": sorted(set(g.data()["mcp_task"]) - g.revoked()),
                         "api_write": sorted(set(g.data()["api_write"]) - g.revoked()), "pending": pending(svc),
                         "can_save": svc.guardstore.can_save(), "saving": svc.guardstore.saving}
        if p == "/api/grants/keep-old" and method == "POST":
            ids = body().get("ids")
            return keep_old(svc, svc.grants, None if ids is None else [str(x) for x in ids if isinstance(x, (str, int))])
        if p == "/api/grants/drop-old" and method == "POST":
            ids = body().get("ids")
            pend = pending(svc)
            left = [x for x in pend if ids is not None and (x.get("id") or x.get("key")) not in [str(i) for i in ids]]
            svc.store.set_setting("sec08_pending", left)
            return 200, {"pending": left}
    except guardstore.GuardError as e:
        return 403, {"error": str(e), "cancelled": e.cancelled, "password": True}
    except (ValueError, TypeError) as e:
        return 400, {"error": str(e)}
    return None
