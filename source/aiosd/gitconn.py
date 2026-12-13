"""Code and git (v0.6): GitHub, GitLab and your own git server, for the AI.

What the AI may do is set per service on the Code and git page, and these are the defaults:
  read code, issues and pull requests ... Allowed   (only in the repositories you pick)
  copy to this computer and pull ........ Allowed   (into Documents/Code)
  commit and push to its own ai/ branch . Asks first
  open pull requests, issues, comments .. Asks first (GitHub and GitLab)
  start workflows or pipelines .......... Asks first (GitHub and GitLab)
  push to main, merge or force-push ..... Asks first, or Never
  delete repositories, branches or tags . Never, and no tool exists for it

Sign-in: a token you paste, or the browser (GitHub's device sign-in, GitLab's own sign-in page) when this
copy of Agent-OS has an OAuth app for it (etc/oauth-apps.json). For your own server: a new SSH key made just
for the AI, a user name and token, or nothing (public, read only). Keys and tokens are kept in a file only you
can read, never in the AI's memory, the action log or a prompt.

Licensed under the Apache License, Version 2.0.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import shlex
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HOSTS = ("github", "gitlab", "custom")
NAMES = {"github": "GitHub", "gitlab": "GitLab", "custom": "Your own git server"}
# The service's word for each permission (shown on the page and on cards).
PERMS = ("read", "clone", "branch", "pr", "ci", "main", "delete")
DEFAULTS = {"read": "allow", "clone": "allow", "branch": "ask", "pr": "ask", "ci": "ask", "main": "ask", "delete": "never"}
CHOICES = {"read": ("allow", "ask", "never"), "clone": ("allow", "ask", "never"), "branch": ("allow", "ask", "never"),
           "pr": ("allow", "ask", "never"), "ci": ("allow", "ask", "never"), "main": ("ask", "never"), "delete": ("never",)}
HUB_ONLY = ("pr", "ci")
BRANCH_PREFIX = "ai/"
SIGNATURE = "\n\n---\nWritten by the AI in Agent-OS for {who}, who said yes before it was opened."

# Tests only: service addresses go to a stand-in server ("https://api.github.com/x" -> "<base>/api.github.com/x"),
# and pushes and clones of https remotes go to bare repositories in a folder. Never set on a real system.
# They count only with AIOS_TEST_MODE=1 and never in the service systemd starts (which sets INVOCATION_ID).
_TESTING = os.environ.get("AIOS_TEST_MODE") == "1" and not os.environ.get("INVOCATION_ID")
TEST_BASE = os.environ.get("AIOS_GIT_TEST_URL", "").rstrip("/") if _TESTING else ""
TEST_REMOTES = os.environ.get("AIOS_GIT_TEST_REMOTES", "") if _TESTING else ""

SAFE_GIT = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "core.pager=cat",
            "-c", "protocol.ext.allow=never", "-c", "commit.gpgSign=false", "-c", "tag.gpgSign=false",
            "-c", "core.editor=true", "-c", "credential.helper="]


def _url(u):
    if TEST_BASE and u.startswith("https://"):
        return TEST_BASE + "/" + u[len("https://"):]
    return u


def clean_branch(name):
    """A branch name the AI may push to: always starts with ai/, plain characters only, and one git accepts."""
    n = re.sub(r"[^A-Za-z0-9._/-]+", "-", str(name or "").strip())
    while True:   # repeat until nothing changes, so "a...b" or "x/.y" can't come back
        m = re.sub(r"/{2,}", "/", n).replace("..", ".").replace("/.", "/").replace("./", "/").strip("-/.")
        m = "/".join(p[:-5] if p.endswith(".lock") else p for p in m.split("/"))
        if m == n:
            break
        n = m
    if n.lower().startswith("ai/"):
        n = n[3:]
    n = n.strip("-/.")[:60].strip("-/.") or "changes"
    if n.endswith(".lock"):
        n = n[:-5] or "changes"
    out = BRANCH_PREFIX + n
    try:
        ok = subprocess.run(["git", "check-ref-format", "--branch", out], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = True
    return out if ok else BRANCH_PREFIX + "changes"


def norm_remote(url):
    """host/owner/repo in lower case, whatever form the address takes (https, ssh://, git@host:path, with or
    without .git or a user name). "" when it isn't a network address."""
    u = str(url or "").strip()
    m = re.match(r"^(?:[a-z+]+://)(?:[^/@]*@)?([^/:]+)(?::\d+)?/(.+)$", u, re.I)
    if not m:
        m = re.match(r"^(?:[^/@:]+@)?([^/:]+):(?!//)(.+)$", u)
    if not m:
        return ""
    path = m.group(2).strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return (m.group(1) + "/" + path).lower()


def safe_repo_name(full):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", full.split("/")[-1]).strip("-.") or "repository"


class GitError(Exception):
    pass


class GitConn:
    def __init__(self, secrets_dir, keys, opener, api_port, apps_file=""):
        self.dir = secrets_dir
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        self.keys = keys                     # cloud.Keys: tokens live there, never in git.json
        self.open_url = opener
        self.port = api_port
        self.apps_file = apps_file or os.environ.get("AIOS_OAUTH_APPS", "/opt/aios/etc/oauth-apps.json")
        self.lock = threading.Lock()
        self.flows = {}                      # host -> sign-in progress
        self.pending = {}                    # state -> (host, verifier, time)

    # ---- the settings file (no secrets in it)
    @property
    def path(self):
        return os.path.join(self.dir, "git.json")

    def _load(self):
        try:
            with open(self.path) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, d):
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(d, f)
        os.replace(tmp, self.path)

    def host(self, h):
        return self._load().get(h) or {}

    def _put(self, h, **kw):
        with self.lock:
            d = self._load()
            row = d.get(h) or {}
            row.update(kw)
            d[h] = row
            self._save(d)
            return row

    def connected(self, h):
        return bool(self.host(h).get("on"))

    def token(self, h):
        return str(self.keys.get("git-" + h) or "")

    def ssh_key_path(self):
        return os.path.join(self.dir, "git-ssh", "id_ed25519")

    def oauth_app(self, h):
        try:
            with open(self.apps_file) as f:
                d = json.load(f)
            return (d.get(h) or {}) if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    # ---- what the AI may do
    def rule(self, h, perm):
        if perm == "delete":
            return "never"
        row = self.host(h)
        if h == "custom" and perm in HUB_ONLY:
            return "never"
        if h == "custom" and row.get("auth") == "none" and perm in ("branch", "main"):
            return "never"               # no sign-in: read and pull only
        v = (row.get("perms") or {}).get(perm, DEFAULTS[perm])
        return v if v in CHOICES[perm] else DEFAULTS[perm]

    def set_rule(self, h, perm, value):
        if h not in HOSTS or perm not in PERMS:
            raise ValueError("Unknown service or permission.")
        if perm == "delete":
            raise ValueError("Deleting repositories, branches or tags is never allowed for the AI. Do it yourself on the site.")
        if h == "custom" and perm in HUB_ONLY:
            raise ValueError("Your own git server has no pull requests or workflows.")
        if value not in CHOICES[perm]:
            raise ValueError("Pick one of: " + ", ".join(CHOICES[perm]) + ".")
        row = self.host(h)
        perms = dict(row.get("perms") or {})
        perms[perm] = value
        self._put(h, perms=perms)
        return self.rule(h, perm)

    def repos(self, h):
        return list(self.host(h).get("repos") or [])

    def picked(self, h, repo):
        return repo in self.repos(h)

    def set_repos(self, h, add=(), remove=()):
        cur = self.repos(h)
        for r in add:
            r = str(r).strip().strip("/")
            if (r and r not in cur and re.match(r"^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)+$", r)
                    and not any(part in (".", "..") for part in r.split("/"))):
                cur.append(r)
        cur = [r for r in cur if r not in set(remove)]
        self._put(h, repos=cur[:200])
        return cur

    def note(self, h, text):
        row = self.host(h)
        rec = ([[time.time(), str(text)[:200]]] + list(row.get("recent") or []))[:12]
        self._put(h, recent=rec)

    # ---- the page
    def view(self):
        out = []
        for h in HOSTS:
            row = self.host(h)
            on = bool(row.get("on"))
            app = self.oauth_app(h)
            v = {"id": h, "name": NAMES[h], "on": on, "account": row.get("account", ""),
                 "base": row.get("base", ""), "url": row.get("url", ""), "auth": row.get("auth", ""),
                 "repos": self.repos(h) if on else [],
                 "recent": [{"at": a, "text": t} for a, t in (row.get("recent") or [])] if on else [],
                 "browser_ok": bool(app.get("client_id")) and h != "custom",
                 "browser_note": "" if (app.get("client_id") or h == "custom") else
                 ("This copy of Agent-OS has no " + NAMES[h] + " sign-in app yet, so paste an access token instead."),
                 "perms": [{"id": p, "value": self.rule(h, p), "choices": list(CHOICES[p]),
                            "locked": p == "delete" or (h == "custom" and row.get("auth") == "none" and p in ("branch", "main"))}
                           for p in PERMS if not (h == "custom" and p in HUB_ONLY)],
                 "flow": self.flows.get(h) or {}}
            if h == "custom":
                v["public_key"] = self.public_key() if row.get("auth") == "ssh" else ""
            out.append(v)
        return {"hosts": out, "connected": sum(1 for x in out if x["on"])}

    # ---- signing in
    def _http(self, method, url, token="", body=None, kind="github", form=False, timeout=30):
        headers = {"Accept": "application/json", "User-Agent": "Agent-OS"}
        if token:
            headers["Authorization"] = ("Bearer " + token) if kind in ("github", "gitlab") else token
        data = None
        if body is not None:
            if form:
                data = urllib.parse.urlencode(body).encode()
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                data = json.dumps(body).encode()
                headers["Content-Type"] = "application/json"
        req = urllib.request.Request(_url(url), data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            try:
                msg = json.loads(detail).get("message") or json.loads(detail).get("error_description") or detail
            except ValueError:
                msg = detail
            if e.code in (401, 403):
                raise GitError(f"The service refused this ({e.code}): {msg}. The token may be wrong, expired, or "
                               "missing the right permission.") from None
            if e.code == 404:
                raise GitError("Not found, or this account can't see it.") from None
            raise GitError(f"The service said {e.code}: {msg}") from None
        except (urllib.error.URLError, OSError) as e:
            raise GitError("Couldn't reach the service: " + str(getattr(e, "reason", e))) from None

    def api_base(self, h):
        if h == "github":
            return "https://api.github.com"
        if h == "gitlab":
            return (self.host(h).get("base") or "https://gitlab.com").rstrip("/") + "/api/v4"
        raise GitError("Your own git server has no web API; the AI uses plain git there.")

    def whoami(self, h, token, base=""):
        if h == "github":
            return self._http("GET", "https://api.github.com/user", token).get("login", "")
        root = (base or "https://gitlab.com").rstrip("/")
        return self._http("GET", root + "/api/v4/user", token, kind="gitlab").get("username", "")

    @staticmethod
    def clean_base(base):
        b = str(base or "https://gitlab.com").strip().rstrip("/")
        if not re.match(r"^https://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?$", b):
            raise ValueError("The address must start with https:// and be the address of the GitLab site.")
        return b

    def connect_token(self, h, token, base=""):
        if h not in ("github", "gitlab"):
            raise ValueError("Tokens here are for GitHub and GitLab.")
        token = str(token or "").strip()
        if not token or len(token) > 400 or re.search(r"\s", token):
            raise ValueError("Paste the whole token, with no spaces.")
        base = self.clean_base(base) if h == "gitlab" else ""
        who = self.whoami(h, token, base)
        self.keys.set("git-" + h, token)
        row = self._put(h, on=True, account=who, auth="token", base=base, connected_at=time.time())
        self.note(h, "Connected by you. Nothing done yet.")
        return row

    def start_browser(self, h, base=""):
        """GitHub: device sign-in (a code to type on github.com). GitLab: its own sign-in page, back to this computer."""
        app = self.oauth_app(h)
        if h not in ("github", "gitlab") or not app.get("client_id"):
            raise ValueError(f"This copy of Agent-OS has no {NAMES.get(h, h)} sign-in app yet. Paste an access token instead.")
        if h == "github":
            d = self._http("POST", "https://github.com/login/device/code",
                           body={"client_id": app["client_id"], "scope": "repo workflow read:user"}, form=True)
            if not d.get("device_code"):
                raise GitError("GitHub didn't start the sign-in. Try again, or paste a token.")
            uri = d.get("verification_uri") or "https://github.com/login/device"
            if not uri.startswith("https://github.com/"):
                raise GitError("GitHub sent back an unexpected sign-in address, so nothing was opened.")
            self.flows[h] = {"state": "browser", "code": d.get("user_code", ""), "url": uri, "at": time.time(), "error": ""}
            self.open_url(uri)
            threading.Thread(target=self._poll_github, args=(app["client_id"], d["device_code"],
                                                              max(2, int(d.get("interval") or 5)),
                                                              int(d.get("expires_in") or 900)), daemon=True).start()
            return self.flows[h]
        base = self.clean_base(base)
        if base != "https://gitlab.com" and not app.get("any_site"):
            raise ValueError("Browser sign-in works with gitlab.com. For your company's GitLab, paste an access token.")
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(16)
        self.pending = {k: v for k, v in self.pending.items() if time.time() - v[2] < 900}
        self.pending[state] = (h, verifier, time.time(), base)
        q = {"client_id": app["client_id"], "redirect_uri": f"http://127.0.0.1:{self.port}/oauth/gitlab",
             "response_type": "code", "state": state, "scope": "api read_user",
             "code_challenge": challenge, "code_challenge_method": "S256"}
        url = base + "/oauth/authorize?" + urllib.parse.urlencode(q)
        self.flows[h] = {"state": "browser", "code": "", "url": base + "/oauth/authorize", "at": time.time(), "error": ""}
        self.open_url(url)
        return self.flows[h]

    def _poll_github(self, client_id, device_code, interval, expires):
        end = time.time() + min(expires, 900)
        while time.time() < end:
            time.sleep(interval)
            if (self.flows.get("github") or {}).get("state") != "browser":
                return               # cancelled
            try:
                d = self._http("POST", "https://github.com/login/oauth/access_token", form=True,
                               body={"client_id": client_id, "device_code": device_code,
                                     "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
            except GitError as e:
                self.flows["github"] = dict(self.flows["github"], state="failed", error=str(e))
                return
            err = d.get("error", "")
            if err == "authorization_pending":
                continue
            if err == "slow_down":
                interval += 5
                continue
            if err or not d.get("access_token"):
                self.flows["github"] = dict(self.flows["github"], state="failed",
                                            error={"access_denied": "You pressed Cancel on GitHub, so nothing was connected.",
                                                   "expired_token": "The code ran out. Press Connect again."}.get(err, "GitHub said: " + err))
                return
            self._finish_token("github", d["access_token"], "")
            return
        self.flows["github"] = dict(self.flows.get("github") or {}, state="failed", error="The code ran out. Press Connect again.")

    def finish_gitlab(self, code, state):
        got = self.pending.pop(state, None)
        if not got or got[0] != "gitlab":
            raise ValueError("This sign-in link is old or was not started here.")
        app = self.oauth_app("gitlab")
        base = got[3]
        d = self._http("POST", base + "/oauth/token", form=True, kind="gitlab",
                       body={"client_id": app.get("client_id", ""), "code": code, "grant_type": "authorization_code",
                             "redirect_uri": f"http://127.0.0.1:{self.port}/oauth/gitlab", "code_verifier": got[1]})
        if not d.get("access_token"):
            raise GitError("GitLab didn't send a key back.")
        self._finish_token("gitlab", d["access_token"], base)

    def _finish_token(self, h, token, base):
        self.flows[h] = dict(self.flows.get(h) or {}, state="saving")
        try:
            who = self.whoami(h, token, base)
        except GitError as e:
            self.flows[h] = dict(self.flows[h], state="failed", error=str(e))
            return
        self.keys.set("git-" + h, token)
        self._put(h, on=True, account=who, auth="browser", base=base, connected_at=time.time())
        self.note(h, "Connected by you. Nothing done yet.")
        self.flows[h] = dict(self.flows[h], state="done", error="")

    def cancel_flow(self, h):
        if h in self.flows:
            self.flows[h] = dict(self.flows[h], state="cancelled")

    # ---- your own server
    @staticmethod
    def clean_remote(url):
        u = str(url or "").strip()
        m = re.match(r"^(ssh|https)://(?:([A-Za-z0-9._-]+)@)?([A-Za-z0-9.-]+)(:\d{1,5})?(/[A-Za-z0-9._~/-]+?)/?$", u)
        if not m or ".." in m.group(5):
            raise ValueError("The address needs to start with ssh:// or https:// and name one repository, "
                             "like ssh://git@git.home.lan/team/shop-site.git.")
        return u.rstrip("/")

    def ensure_ssh_key(self):
        p = self.ssh_key_path()
        if os.path.exists(p) and os.path.exists(p + ".pub"):
            return p
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
        k = Ed25519PrivateKey.generate()
        priv = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption())
        pub = k.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(priv)
        with open(p + ".pub", "wb") as f:
            f.write(pub + b" agent-os-ai\n")
        return p

    def public_key(self):
        try:
            with open(self.ssh_key_path() + ".pub") as f:
                return f.read().strip()
        except OSError:
            return ""

    def custom_env(self, auth=None, user="", token="", url=""):
        row = self.host("custom")
        auth = auth or row.get("auth", "none")
        env = {}
        if auth == "ssh":
            known = os.path.join(self.dir, "git-ssh", "known_hosts")
            env["GIT_SSH_COMMAND"] = (f"ssh -F /dev/null -i {shlex.quote(self.ensure_ssh_key())} -o IdentitiesOnly=yes "
                                      f"-o BatchMode=yes -o UserKnownHostsFile={shlex.quote(known)} "
                                      "-o StrictHostKeyChecking=accept-new")
        elif auth == "https":
            user = user or row.get("user", "")
            token = token or self.token("custom")
            if token:
                env.update(self._header_env(user or "git", token, url or row.get("url", "")))
        return env

    @staticmethod
    def _header_env(user, token, url=""):
        """The token goes only to that one repository address (http.<url>.extraHeader), never to any host."""
        basic = base64.b64encode(f"{user}:{token}".encode()).decode()
        key = f"http.{url}.extraHeader" if url.startswith("https://") else "http.extraHeader"
        return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": key,
                "GIT_CONFIG_VALUE_0": "Authorization: Basic " + basic}

    def test_custom(self, url, auth, user="", token=""):
        url = self.clean_remote(url)
        if auth not in ("ssh", "https", "none"):
            raise ValueError("Pick how to sign in.")
        if auth == "ssh" and not url.startswith("ssh://"):
            raise ValueError("An SSH key needs an ssh:// address.")
        if auth in ("https", "none") and not url.startswith("https://"):
            raise ValueError("A token or no sign-in needs an https:// address.")
        env = self.custom_env(auth, user, token, url)
        r = self.git(None, "ls-remote", "--heads", "--", self.remote_for(url), env=env, timeout=25)
        host = urllib.parse.urlparse(url).hostname or url
        repo = urllib.parse.urlparse(url).path.strip("/")
        if r.returncode != 0:
            err = (r.stderr or r.stdout).strip().splitlines()[-1:] or ["no answer"]
            hint = (" Add the public key below to the server first." if auth == "ssh" and
                    re.search(r"denied|publickey", err[0], re.I) else "")
            return {"ok": False, "text": f"Couldn't read {repo} on {host}: {err[0][:200]}.{hint}"}
        return {"ok": True, "text": f"Reached {host} and read {repo}. Pushing is checked the first time the AI asks you to push."}

    def add_custom(self, url, auth, user="", token=""):
        url = self.clean_remote(url)
        t = self.test_custom(url, auth, user, token)
        if not t["ok"]:
            raise GitError(t["text"])
        if auth == "https":
            self.keys.set("git-custom", str(token or "").strip())
        else:
            self.keys.delete("git-custom")
        repo = urllib.parse.urlparse(url).path.strip("/")
        repo = repo[:-4] if repo.endswith(".git") else repo
        host = urllib.parse.urlparse(url).hostname or ""
        self._put("custom", on=True, url=url, auth=auth, user=str(user or "")[:80], account=host, repos=[repo],
                  connected_at=time.time())
        self.note("custom", "Connected by you. Nothing done yet.")
        return t

    def disconnect(self, h):
        if h not in HOSTS:
            raise ValueError("Unknown service.")
        self.keys.delete("git-" + h)
        if h == "custom":
            for p in (self.ssh_key_path(), self.ssh_key_path() + ".pub"):
                try:
                    os.remove(p)
                except OSError:
                    pass
        self.flows.pop(h, None)
        with self.lock:
            d = self._load()
            keep = {"perms": (d.get(h) or {}).get("perms", {})}     # your limits stay for next time
            d[h] = keep
            self._save(d)

    # ---- reading (web API)
    def _api(self, h, method, path, body=None):
        if not self.connected(h):
            raise GitError(f"{NAMES[h]} isn't connected. Connect it on the Code and git page.")
        return self._http(method, self.api_base(h) + path, self.token(h), body=body, kind=h)

    @staticmethod
    def _pid(repo):
        return urllib.parse.quote(repo, safe="")

    def available(self, h):
        """Repositories this account can see, to pick from."""
        if h == "github":
            d = self._api(h, "GET", "/user/repos?per_page=100&sort=updated")
            return [{"name": r.get("full_name", ""), "note": "private" if r.get("private") else "public"} for r in d or []]
        if h == "gitlab":
            d = self._api(h, "GET", "/projects?membership=true&per_page=100&order_by=last_activity_at")
            return [{"name": r.get("path_with_namespace", ""), "note": r.get("visibility", "")} for r in d or []]
        return [{"name": r, "note": "over SSH" if self.host(h).get("auth") == "ssh" else "over https"} for r in self.repos(h)]

    def default_branch(self, h, repo):
        if h == "github":
            return self._api(h, "GET", f"/repos/{repo}").get("default_branch") or "main"
        if h == "gitlab":
            return self._api(h, "GET", f"/projects/{self._pid(repo)}").get("default_branch") or "main"
        return "main"

    def read(self, h, repo, what, path=""):
        path = str(path or "").strip("/")
        if ".." in path.split("/"):
            raise GitError("That path isn't allowed.")
        qp = urllib.parse.quote(path)
        if h == "github":
            if what in ("files", "file"):
                d = self._api(h, "GET", f"/repos/{repo}/contents/{qp}")
                if isinstance(d, list):
                    return "\n".join(f"{x.get('type','')}\t{x.get('path','')}" for x in d) or "(empty folder)"
                if d.get("encoding") == "base64":
                    return base64.b64decode(d.get("content", "")).decode("utf-8", "replace")
                return str(d.get("content", ""))
            if what == "issues":
                d = self._api(h, "GET", f"/repos/{repo}/issues?state=open&per_page=20")
                return "\n".join(f"#{x['number']} {x.get('title','')} ({'pull request' if 'pull_request' in x else 'issue'}) "
                                 f"by {x.get('user',{}).get('login','')}\n{(x.get('body') or '')[:400]}" for x in d) or "No open issues."
            if what == "pulls":
                d = self._api(h, "GET", f"/repos/{repo}/pulls?state=open&per_page=20")
                return "\n".join(f"#{x['number']} {x.get('title','')} {x.get('head',{}).get('ref','')} -> "
                                 f"{x.get('base',{}).get('ref','')}" for x in d) or "No open pull requests."
            if what == "commits":
                d = self._api(h, "GET", f"/repos/{repo}/commits?per_page=15")
                return "\n".join(f"{x.get('sha','')[:8]} {x.get('commit',{}).get('message','').splitlines()[0][:100]}"
                                 for x in d) or "No commits."
        elif h == "gitlab":
            pid = self._pid(repo)
            if what == "files":
                d = self._api(h, "GET", f"/projects/{pid}/repository/tree?per_page=100&path={qp}")
                return "\n".join(f"{x.get('type','')}\t{x.get('path','')}" for x in d) or "(empty folder)"
            if what == "file":
                ref = urllib.parse.quote(self.default_branch(h, repo))
                req = urllib.request.Request(_url(self.api_base(h) + f"/projects/{pid}/repository/files/"
                                                  f"{urllib.parse.quote(path, safe='')}/raw?ref={ref}"),
                                             headers={"Authorization": "Bearer " + self.token(h)})
                try:
                    with urllib.request.urlopen(req, timeout=30) as r:
                        return r.read(400_000).decode("utf-8", "replace")
                except urllib.error.HTTPError as e:
                    raise GitError(f"GitLab said {e.code} for that file.") from None
            if what == "issues":
                d = self._api(h, "GET", f"/projects/{pid}/issues?state=opened&per_page=20")
                return "\n".join(f"#{x['iid']} {x.get('title','')} by {x.get('author',{}).get('username','')}\n"
                                 f"{(x.get('description') or '')[:400]}" for x in d) or "No open issues."
            if what == "pulls":
                d = self._api(h, "GET", f"/projects/{pid}/merge_requests?state=opened&per_page=20")
                return "\n".join(f"!{x['iid']} {x.get('title','')} {x.get('source_branch','')} -> {x.get('target_branch','')}"
                                 for x in d) or "No open merge requests."
            if what == "commits":
                d = self._api(h, "GET", f"/projects/{pid}/repository/commits?per_page=15")
                return "\n".join(f"{x.get('short_id','')} {x.get('title','')[:100]}" for x in d) or "No commits."
        raise GitError("What to read: files, file, issues, pulls or commits.")

    def open_pr(self, h, repo, branch, base, title, body):
        if h == "github":
            d = self._api(h, "POST", f"/repos/{repo}/pulls", {"title": title, "head": branch, "base": base, "body": body})
            return {"number": d.get("number"), "url": d.get("html_url", "")}
        if h == "gitlab":
            d = self._api(h, "POST", f"/projects/{self._pid(repo)}/merge_requests",
                          {"source_branch": branch, "target_branch": base, "title": title, "description": body})
            return {"number": d.get("iid"), "url": d.get("web_url", "")}
        raise GitError("Your own git server has no pull requests.")

    def comment(self, h, repo, number, body, on="issue"):
        if h == "github":   # GitHub keeps pull request comments with issues
            self._api(h, "POST", f"/repos/{repo}/issues/{int(number)}/comments", {"body": body})
        elif h == "gitlab":
            where = "merge_requests" if on == "pr" else "issues"
            self._api(h, "POST", f"/projects/{self._pid(repo)}/{where}/{int(number)}/notes", {"body": body})
        else:
            raise GitError("Your own git server has no issues.")

    def run_ci(self, h, repo, workflow, ref):
        if h == "github":
            wf = urllib.parse.quote(str(workflow or "").strip(), safe="")
            if not wf:
                raise GitError("Name the workflow file, like build.yml.")
            self._api(h, "POST", f"/repos/{repo}/actions/workflows/{wf}/dispatches", {"ref": ref})
            return "Started."
        if h == "gitlab":
            d = self._api(h, "POST", f"/projects/{self._pid(repo)}/pipeline", {"ref": ref})
            return f"Started pipeline {d.get('id', '')}."
        raise GitError("Your own git server has no workflows.")

    # ---- plain git (clone, pull, push)
    def clone_url(self, h, repo):
        if h == "github":
            return f"https://github.com/{repo}.git"
        if h == "gitlab":
            return (self.host(h).get("base") or "https://gitlab.com").rstrip("/") + f"/{repo}.git"
        return self.host(h).get("url", "")

    def remote_for(self, url):
        """Tests only: https remotes go to bare repositories in a folder."""
        if TEST_REMOTES and url.startswith(("https://", "ssh://")):
            p = urllib.parse.urlparse(url)
            return os.path.join(TEST_REMOTES, p.hostname or "host", p.path.strip("/"))
        return url

    def auth_env(self, h, repo=""):
        if h == "custom":
            return self.custom_env()
        tok = self.token(h)
        if not tok:
            return {}
        return self._header_env("x-access-token" if h == "github" else "oauth2", tok, self.clone_url(h, repo) if repo else "")

    @staticmethod
    def git(folder, *argv, env=None, timeout=120):
        base = ["git"] + (["-C", folder] if folder else []) + SAFE_GIT
        if TEST_REMOTES:
            base += ["-c", "protocol.file.allow=always"]
        else:
            base += ["-c", "protocol.file.allow=never"]
        e = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        e.update({"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true", "SSH_ASKPASS": "true", "GIT_CONFIG_NOSYSTEM": "1"})
        e.update(env or {})
        return subprocess.run(base + list(argv), capture_output=True, text=True, timeout=timeout, env=e)

    def match_folder(self, folder):
        """(host, repo) when a local folder's origin, for fetching and for every push address, is one of your
        connected, picked repositories. Any form of address counts (https, ssh, git@host:path)."""
        fetch = self.git(folder, "remote", "get-url", "origin").stdout.strip()
        pushes = [u.strip() for u in self.git(folder, "remote", "get-url", "--push", "--all", "origin").stdout.splitlines()
                  if u.strip()]
        if not fetch or len(pushes) != 1:
            return None, None
        for h in HOSTS:
            if not self.connected(h):
                continue
            for repo in self.repos(h):
                cu = self.clone_url(h, repo)
                want = {norm_remote(cu)}
                local = self.remote_for(cu)
                if all((norm_remote(u) in want) or (u == local) for u in (fetch, pushes[0])):
                    return h, repo
        return None, None

    def service_of(self, url):
        """The connected service whose server an address points at (even a repository that isn't picked)."""
        n = norm_remote(url)
        if not n:
            return None
        hostname = n.split("/")[0]
        for h in HOSTS:
            if not self.connected(h):
                continue
            base = self.clone_url(h, "x/y") if h != "custom" else self.host(h).get("url", "")
            if base and norm_remote(base).split("/")[0] == hostname:
                return h
        return None
