#!/bin/bash
# Start the AI service on port 7700 with the fake model and some tasks in every state,
# for looking at the desk (taskdesk/main.qml) without a real model. Stop it with Ctrl+C.
#   AIOS_SRC=~/src/agent-os tests/desk-demo.sh
set -u
SRC="${AIOS_SRC:-/opt/aios}"
T="$(mktemp -d /tmp/aios-demo.XXXX)"
P="${DEMO_PORT:-7700}"
mkdir -p "$T/home/Documents" "$T/sys"
printf 'month,sales\nJan,1200\nFeb,1850\nMar,2400\n' > "$T/home/Documents/sales.csv"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
# DEMO_CONN=1 (v0.7): fake Firefox and Thunderbird on PATH (tests/fake_bidi.py, tests/fake_thunderbird.py), two Google
# services connected, the Svareon add-on in Thunderbird and a task working in its Firefox tab. Nothing reaches the internet.
XPATH=/usr/bin:/bin
if [ -n "${DEMO_CONN:-}" ]; then
  mkdir -p "$T/bin" "$T/home/.thunderbird/p1.default" "$T/home/.local/share/aios/secrets"
  printf '#!/bin/sh\nexec python3 %s/tests/fake_bidi.py --control %s "$@"\n' "$SRC" "$((P+6))" > "$T/bin/firefox-esr"
  printf '#!/bin/sh\nexec python3 %s/tests/fake_thunderbird.py --home %s "$@"\n' "$SRC" "$T/home" > "$T/bin/thunderbird"
  chmod +x "$T/bin/firefox-esr" "$T/bin/thunderbird"
  printf '[Profile0]\nName=default\nIsRelative=1\nPath=p1.default\nDefault=1\n' > "$T/home/.thunderbird/profiles.ini"
  for s in spreadsheets:sheets documents:docs calendar:calendar; do
    printf '{"access_token": "demo", "refresh_token": "demo", "expires_in": 3600, "obtained": 9999999999, "account": "alex@example.com", "scope": "openid email https://www.googleapis.com/auth/%s.readonly"}' "${s%%:*}" \
      > "$T/home/.local/share/aios/secrets/token-google-${s##*:}.json"
  done
  chmod 600 "$T/home/.local/share/aios/secrets/"*
  XPATH="$T/bin:/usr/bin:/bin"
fi
env -i PATH="$XPATH" AIOS_TB_ADDON="$SRC/thunderbird-addon" AIOS_LAUNCH_WAIT=1 AIOS_OAUTH_APPS="$T/no-oauth-apps.json" FAKE_READABLE=1 HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" \
  AIOS_NET_TEST="${AIOS_NET_TEST:-}" AIOS_WRITER_FAKE="${AIOS_WRITER_FAKE:-}" AIOS_TOKEN_FILE="$T/token" AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))" 2>/dev/null; pkill -f "fake_bidi.py --control $((P+6))( |$)" 2>/dev/null
      pkill -f "fake_thunderbird.py --home $T/home" 2>/dev/null; rm -rf "$T"' EXIT
api() { P=$P TOKFILE="$T/token" python3 - "$@" <<'PY'
import json, sys, urllib.request
m, path = sys.argv[1], sys.argv[2]
body = json.dumps(json.loads(sys.argv[3])).encode() if len(sys.argv) > 3 else None
tok = open(__import__("os").environ["TOKFILE"]).read().strip() if __import__("os").path.exists(__import__("os").environ["TOKFILE"]) else ""
r = urllib.request.Request("http://127.0.0.1:" + __import__("os").environ["P"] + path, data=body, method=m, headers={"Content-Type": "application/json", "X-AIOS-Token": tok})
print(urllib.request.urlopen(r, timeout=10).read().decode())
PY
}
for _ in $(seq 1 60); do api GET /api/health >/dev/null 2>&1 && break; sleep 1; done
for _ in $(seq 1 60); do api GET /api/state | grep -q '"status": "ready"' && break; sleep 1; done
api POST /api/settings '{"max_tasks": 3}' >/dev/null
task() { api POST /api/tasks "{\"prompt\": \"$1\"}" | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])'; }
if [ -n "${DEMO_CONN:-}" ]; then
  api POST /api/connectors/google/client '{"client_id": "1234567890-demo.apps.googleusercontent.com", "client_secret": "demo-secret"}' >/dev/null
  api POST /api/mail/addon '{}' >/dev/null; api POST /api/mail/open '{}' >/dev/null
  # a task in its Firefox tab: it opened a page (allowed), and now asks before it clicks
  w=$(task "Find a USB-C hub on shop.example"); for _ in $(seq 1 30); do api GET /api/state | grep -q '"kind": "web.read"' && break; sleep 1; done
  rid=$(api GET /api/state | python3 -c "import json,sys;t=[x for x in json.load(sys.stdin)['tasks'] if x['id']=='$w'][0];print((t.get('request') or {}).get('id',''))")
  [ -n "$rid" ] && api POST "/api/tasks/$w/decide" "{\"request\": \"$rid\", \"decision\": \"once\"}" >/dev/null
  for _ in $(seq 1 30); do api GET /api/state | grep -q '"kind": "web.act"' && break; sleep 1; done
fi
task "What is using my disk?" >/dev/null; sleep 3
a=$(task "Draft the agenda for Monday's client demo"); sleep 1
task "Chart the sales in my spreadsheet" >/dev/null; sleep 1
b=$(task "Summarize the Q3 report in Documents"); sleep 1
task "Compare prices for a 16 GB laptop" >/dev/null; sleep 1
task "Write release notes for v0.3" >/dev/null; sleep 4
api POST "/api/tasks/$b/pause" '{}' >/dev/null
echo "demo ready on http://127.0.0.1:$P (data in $T); the desk needs --token-file=$T/token and QML_XHR_ALLOW_FILE_READ=1"
wait $pid
