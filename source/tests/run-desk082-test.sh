#!/bin/bash
# Run the v0.8.2 desk suite (tests/desk082_test.py: Home and Deck in one screen, the model button, Stop, the state sent
# as changes only (DK-1), the start screen and Alt+F4 (DK-2), contrast, idle CPU) against a throw-away copy of the AI
# service that talks to tests/fake_llama.py, with tests/fake_wlrctl.py standing in for wlrctl.
#   AIOS_SRC=~/src/local-ai-os AIOS_TEST_PORT=8500 tests/run-desk082-test.sh
#   DESK082_OUT=/some/folder keeps the QML phase's pictures there. DESK082_IDLE_S sets the idle measure (default 40 s).
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-8500}"   # the service; the stand-in model uses P+1 and P+2
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-desk082-test.XXXX)"
mkdir -p "$T/home/Documents" "$T/sys" "$T/guard" "$T/bin" "$T/wlr" "$T/run"
chmod 700 "$T/run"
printf 'month,sales\nJan,1200\nFeb,1850\nMar,2400\n' > "$T/home/Documents/sales.csv"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test qwen3-embedding-0.6b-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
# "wlrctl" on PATH is the stand-in: its windows are in $T/wlr/windows.json, what it was asked to do in $T/wlr/log
printf '#!/bin/sh\nexec python3 %s/tests/fake_wlrctl.py "$@"\n' "$SRC" > "$T/bin/wlrctl"; chmod +x "$T/bin/wlrctl"
echo '[]' > "$T/wlr/windows.json"
env -i PATH="$T/bin:/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" AIOS_TOKEN_FILE="$T/run/token" \
  FAKE_WLR_FILE="$T/wlr/windows.json" FAKE_WLR_LOG="$T/wlr/log" \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && break; sleep 1; done
args=(--base "http://127.0.0.1:$P" --home "$T/home" --src "$SRC" --guard "$T/guard")
pass=0; total=0; rc=0
for phase in unit static service qml idle; do
  extra=()
  [ "$phase" = service ] && extra=(--wlr "$T/wlr")
  [ "$phase" = qml ] || [ "$phase" = idle ] && extra=(--token-file "$T/run/token" --out "${DESK082_OUT:-}")
  echo "=== $phase"
  out="$(python3 "$SRC/tests/desk082_test.py" --phase "$phase" "${args[@]}" "${extra[@]}" 2>&1)"; r=$?
  echo "$out"
  [ $r -ne 0 ] && rc=1
  line="$(echo "$out" | grep -E '^RESULT [0-9]+/[0-9]+ passed' | tail -n 1)"
  if [ -n "$line" ]; then
    n="${line#RESULT }"; n="${n%% *}"; pass=$((pass + ${n%/*})); total=$((total + ${n#*/}))
  else
    rc=1; echo "($phase did not finish)"
  fi
done
echo "TOTAL $pass/$total passed"
if [ $rc -ne 0 ]; then echo "--- last lines of the service log:"; tail -n 40 "$T/aiosd.log"; fi
kill "$pid" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))( |$)" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+2))( |$)" 2>/dev/null
wait "$pid" 2>/dev/null
rm -rf "$T"
exit $rc
