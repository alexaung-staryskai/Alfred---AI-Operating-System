"""Secret hiding for the AI terminal (v0.8 step 3b).

Before the model sees anything from a terminal, passwords, tokens and keys are replaced with "[hidden: <kind>]".
The terminal's recorder (overlay/opt/aios/bin/aios-term) runs this when it hands its lines over, and the service
(aiosd/termai.py) runs it again on everything it receives, so a recorder from an older install still can't leak one.
Copy conversation in the task window uses the same patterns (plan: task windows, "Copy anything").

mask(text) -> (masked text, number of items hidden). No model and no network: plain regular expressions.

Kinds hidden (each has a fixture in tests/term08_test.py):
  private key      -----BEGIN ... PRIVATE KEY----- blocks (also when cut off before their END line)
  password         password=, passwd:, pwd=, "password": "...", --password x, -p'x' with mysql, sshpass -p x
  secret           secret=, client_secret=, api_key=, apikey=, access_key=, auth_token= and the like
  token            Authorization: Bearer / Basic / token headers, X-...-Token: and X-Api-Key: headers
  GitHub token     ghp_ gho_ ghu_ ghs_ ghr_ and github_pat_
  GitLab token     glpat-
  cloud key        AWS access key ids (AKIA, ASIA) and aws_secret_access_key, Google API keys (AIza)
  Slack token      xoxb- xoxp- xoxa- xoxr- xoxs-
  API key          sk-... (OpenAI, Anthropic and others), Stripe sk_live_ / rk_live_ keys
  JWT              three dot-joined base64 parts starting eyJ
  address with a password   scheme://user:password@host
  variable         export NAME=value where NAME says TOKEN, SECRET, PASSWORD, PASSWD, API_KEY or PRIVATE_KEY

Licensed under the Apache License, Version 2.0.
"""
import re

_VAL = r"(?:\"[^\"\n]{1,400}\"|'[^'\n]{1,400}'|[^\s\"',;&|<>]{1,400})"

# (kind, compiled pattern, group to hide or 0 for the whole match). Order matters: longer, surer patterns first.
_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END (?:[A-Z0-9]+ )*PRIVATE KEY"
                               r"(?: BLOCK)?-----|\Z)", re.S), 0),
    ("address with a password", re.compile(r"\b[a-z][a-z0-9+.-]{1,20}://[^\s:/@]{1,80}:([^\s@/]{1,200})@", re.I), 1),
    ("token", re.compile(r"(?i)\b(?:authorization|proxy-authorization)\s*[:=]\s*(?:bearer|basic|token|digest)?\s*"
                         r"([A-Za-z0-9._~+/=-]{8,})"), 1),
    ("token", re.compile(r"(?i)\bx-[a-z0-9-]*(?:token|api-key|apikey|auth)\s*:\s*([A-Za-z0-9._~+/=-]{6,})"), 1),
    ("token", re.compile(r"(?i)\bbearer\s+([A-Za-z0-9._~+/=-]{16,})"), 1),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,255}|github_pat_[A-Za-z0-9_]{20,255})\b"), 0),
    ("GitLab token", re.compile(r"\bglpat-[A-Za-z0-9_-]{16,}\b"), 0),
    ("cloud key", re.compile(r"\b(?:AKIA|ASIA|AGPA|AIDA|AROA|ANPA)[0-9A-Z]{16}\b"), 0),
    ("cloud key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), 0),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), 0),
    ("API key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b"), 0),
    ("API key", re.compile(r"\bsk-(?:[A-Za-z0-9_-]{2,20}-)?[A-Za-z0-9_-]{20,}\b"), 0),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), 0),
    ("password", re.compile(r"(?i)[\"']?\b(?:password|passwd|passphrase|pwd)[\"']?\s*[:=]\s*(" + _VAL + ")"), 1),
    ("password", re.compile(r"(?i)(?:--password|--passwd|--pass)(?:=|\s+)(" + _VAL + ")"), 1),
    ("password", re.compile(r"(?i)\bsshpass\s+-p\s*(" + _VAL + ")"), 1),
    ("password", re.compile(r"(?i)\b(?:mysql|mysqldump|mariadb)\b[^\n|;&]*?\s-p(?!\s)(" + _VAL + ")"), 1),
    ("variable", re.compile(r"(?i)\b(?:export\s+|set\s+)?[A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|PRIVATE_KEY|"
                            r"ACCESS_KEY)[A-Z0-9_]*\s*=\s*(" + _VAL + ")"), 1),
    ("secret", re.compile(r"(?i)[\"']?\b(?:client_secret|secret_key|secret|api_key|apikey|access_key|auth_token|"
                          r"access_token|refresh_token|private_key|token)[\"']?\s*[:=]\s*(" + _VAL + ")"), 1),
]

_HIDDEN = re.compile(r"^\[hidden: [a-zA-Z ]+\]$")


def mask(text):
    """(text with every secret replaced by "[hidden: <kind>]", how many were hidden)."""
    if not text:
        return text or "", 0
    n = 0
    for kind, rx, grp in _PATTERNS:
        def rep(m, kind=kind, grp=grp):
            nonlocal n
            val = m.group(grp) if grp else m.group(0)
            core = val.strip("\"'")
            if not core or _HIDDEN.match(core) or core.startswith("[hidden:") or core in ("[hidden", "***", "<hidden>"):
                return m.group(0)
            n += 1
            if not grp:
                return f"[hidden: {kind}]"
            a, b = m.span(grp)
            s = m.start(0)
            return m.group(0)[:a - s] + f"[hidden: {kind}]" + m.group(0)[b - s:]
        text = rx.sub(rep, text)
    return text, n


def kinds():
    """The kinds of secret hidden, for the settings page and the tests."""
    return sorted({k for k, _rx, _g in _PATTERNS})
