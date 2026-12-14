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
env -i PATH=/usr/bin:/bin FAKE_READABLE=1 HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" \
  AIOS_NET_TEST="${AIOS_NET_TEST:-}" AIOS_WRITER_FAKE="${AIOS_WRITER_FAKE:-}" AIOS_TOKEN_FILE="$T/token" AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) \
  python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))" 2>/dev/null; rm -rf "$T"' EXIT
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
task "What is using my disk?" >/dev/null; sleep 3
a=$(task "Draft the agenda for Monday's client demo"); sleep 1
task "Chart the sales in my spreadsheet" >/dev/null; sleep 1
b=$(task "Summarize the Q3 report in Documents"); sleep 1
task "Compare prices for a 16 GB laptop" >/dev/null; sleep 1
task "Write release notes for v0.3" >/dev/null; sleep 4
api POST "/api/tasks/$b/pause" '{}' >/dev/null
echo "demo ready on http://127.0.0.1:$P (data in $T); the desk needs --token-file=$T/token and QML_XHR_ALLOW_FILE_READ=1"
wait $pid
