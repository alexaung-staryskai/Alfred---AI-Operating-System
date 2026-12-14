#!/bin/bash
# Run the look tests (tests/look_test.py, v0.7): themes, the welcome screen choice, the Deck's photos and the
# daily change, the Svareon name and the boot screens. Starts throw-away copies of the AI service that talk to
# tests/fake_llama.py: a new data folder, the same folder after a restart, and a folder from an older version.
# Nothing here touches your own settings.
#   tests/run-look-test.sh            # uses the installed OS files under /opt/aios
#   AIOS_SRC=~/src/local-ai-os AIOS_TEST_PORT=8470 tests/run-look-test.sh
#
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-7980}"   # the service port; the stand-in model uses P+1 and P+2
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-look-test.XXXX)"
pid=""
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test; do mkdir -p "$T/sys"; head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done

start() {     # start <home dir>: the service for that home, then wait until it answers
  mkdir -p "$1/Downloads" "$1/Documents" "$T/guard"
  env -i PATH=/usr/bin:/bin HOME="$1" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
    AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
    AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" \
    AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" \
    python3 "$SRC/aiosd/aiosd.py" >> "$T/aiosd.log" 2>&1 &
  pid=$!
  N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
  for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && return 0; sleep 1; done
  return 1
}
stop() {
  [ -n "$pid" ] && kill "$pid" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))( |$)" 2>/dev/null
  [ -n "$pid" ] && wait "$pid" 2>/dev/null; pid=""
}
trap 'stop; rm -rf "$T"' EXIT

rc=0
run() { python3 "$SRC/tests/look_test.py" --base "http://127.0.0.1:$P" --src "$SRC" --guard "$T/guard" "$@" | tee -a "$T/out.txt"; [ "${PIPESTATUS[0]}" -eq 0 ] || rc=1; }

echo "== a new data folder"
start "$T/home" && run --phase fresh --home "$T/home"; stop
echo "== the same folder after a restart"
start "$T/home" && run --phase again --home "$T/home"; stop

echo "== a data folder from an older version (its settings have no theme)"
start "$T/old" && stop
python3 - "$T/old/.local/share/aios/aios.db" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1]); c.execute("DELETE FROM settings WHERE key='theme'"); c.commit()
PY
start "$T/old" && run --phase older --home "$T/old"; stop

echo "== the files"
run --phase static

ok=$(grep -c '^PASS' "$T/out.txt"); all=$(grep -c '^\(PASS\|FAIL\)' "$T/out.txt")
echo "LOOK TOTAL $ok/$all passed"
if [ $rc -ne 0 ] || [ "$ok" != "$all" ]; then echo "--- last lines of the service log:"; tail -n 30 "$T/aiosd.log"; rc=1; fi
exit $rc
