#!/bin/bash
# Run the v0.8.2 desk text and command box suite (tests/ui082_test.py: answers and names drawn on the desk load no
# pictures from the web, the shared esc() and MdSafe.safe() are used everywhere, the command box keeps its own network)
# against a throw-away copy of the AI service that talks to tests/fake_llama.py.
#   AIOS_SRC=~/src/local-ai-os AIOS_TEST_PORT=8600 tests/run-ui082-test.sh
#   UI082_OUT=/some/folder keeps the QML phase's pictures there.
# The local picture server listens on AIOS_TEST_PORT+50 (and +51, +52 for the command box checks).
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-8600}"   # the service; the stand-in model uses P+1 and P+2
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-ui082-test.XXXX)"
mkdir -p "$T/home/Documents" "$T/sys" "$T/guard" "$T/run"
chmod 700 "$T/run"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test qwen3-embedding-0.6b-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
env -i PATH="/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" AIOS_TOKEN_FILE="$T/run/token" \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && break; sleep 1; done
args=(--base "http://127.0.0.1:$P" --home "$T/home" --src "$SRC" --hits-port $((P+50)))
pass=0; total=0; rc=0
for phase in static unit sandbox qml; do
  extra=()
  [ "$phase" = qml ] && extra=(--token-file "$T/run/token" --out "${UI082_OUT:-}")
  echo "=== $phase"
  out="$(python3 "$SRC/tests/ui082_test.py" --phase "$phase" "${args[@]}" "${extra[@]}" 2>&1)"; r=$?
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
