#!/bin/bash
# The Settings "Folders" test: GET /api/settings lists where skills, connectors, memory and models are kept, and
# POST /api/open_folder opens only those folders, by id. It runs a throw-away copy of the AI service with the fake
# model (tests/fake_llama.py) and a fake file manager (pcmanfm-qt) that only writes down what it was asked to open.
#   AIOS_SRC=~/src/agent-os AIOS_TEST_PORT=7800 tests/run-paths-test.sh
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-7790}"   # the service; the stand-in model uses P+1 and P+2, the phone page P+4
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-paths-test.XXXX)"
mkdir -p "$T/home/Documents" "$T/sys" "$T/bin" "$T/run"
chmod 700 "$T/run"
head -c 1000 /dev/zero > "$T/sys/Qwen3.5-0.8B-test.gguf"
# The fake file manager: one line per folder it was asked to open.
cat > "$T/bin/pcmanfm-qt" <<EOF
#!/bin/sh
echo "\$*" >> "$T/opened.log"
EOF
chmod +x "$T/bin/pcmanfm-qt"

env -i PATH="$T/bin:/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" \
  AIOS_PHONE_PORT=$((P+4)) AIOS_PHONE_BIND=127.0.0.1 AIOS_LAUNCH_WAIT=0.5 XDG_RUNTIME_DIR="$T/run" \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" >> "$T/aiosd.log" 2>&1 &
PID=$!
stop() {
  kill "$PID" 2>/dev/null
  for _ in $(seq 1 50); do kill -0 "$PID" 2>/dev/null || break; sleep 0.2; done
  pkill -f "fake_llama.py.*--port $((P+1))( |\$)" 2>/dev/null
  pkill -f "fake_llama.py.*--port $((P+2))( |\$)" 2>/dev/null
}
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
up=0
for _ in $(seq 1 "$N"); do
  python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && { up=1; break; }
  sleep 1
done
if [ $up != 1 ]; then
  echo "FAIL the service didn't start"; tail -n 60 "$T/aiosd.log"; stop; rm -rf "$T"; exit 1
fi

python3 "$SRC/tests/paths_test.py" --base http://127.0.0.1:$P --home "$T/home" --src "$SRC" --tmp "$T"
rc=$?
[ $rc -ne 0 ] && tail -n 60 "$T/aiosd.log"
stop
wait 2>/dev/null
[ "${KEEP:-0}" = 1 ] && echo "kept $T" || rm -rf "$T"
exit $rc
