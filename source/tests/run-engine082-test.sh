#!/bin/bash
# Run the v0.8.2 engine tests (tests/engine082_test.py): 16,384 word-pieces in compressed memory, side calls on their
# own slot, the same prompt start reused between turns, no draft model under 12 GB, and the first-start speed check.
# Two throw-away copies of the AI service talk to tests/fake_llama.py: one that thinks it has 16 GB of memory and one
# below the 8 GB floor. The model files are tiny made-up GGUF files; nothing is downloaded, nothing reaches the internet.
#   AIOS_SRC=~/src/local-ai-os AIOS_TEST_PORT=8600 tests/run-engine082-test.sh
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-8600}"   # 16 GB service P (engine P+1, embeddings P+2); low-memory service P+10 (P+11, P+12)
LLAMA_SRC="${AIOS_LLAMA_SRC:-/home/user/aios/work-ubuntu-amd64/llama.cpp}"
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-engine082-test.XXXX)"
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
rc=0

python3 "$SRC/tests/engine082_test.py" --part unit --src "$SRC" --llama-src "$LLAMA_SRC" || rc=1

run_service() {   # name port ram_gib auto speeds
  local name=$1 port=$2 ram=$3 auto=$4 d="$T/$1"
  mkdir -p "$d/home/Downloads" "$d/home/Documents" "$d/sys" "$d/guard" "$d/args"
  python3 "$SRC/tests/engine082_test.py" --make-models "$d/sys"
  echo "$5" > "$d/speed.json"     # how much faster the fake engine says each speed-up makes it
  env -i PATH="/usr/bin:/bin" HOME="$d/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$d/sys" \
    AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$d/nodisk" AIOS_IMPORT_DIR="$d/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
    AIOS_PORT=$port AIOS_LLAMA_PORT=$((port+1)) AIOS_EMBED_PORT=$((port+2)) AIOS_TOKEN="$TOK" AIOS_LAUNCH_WAIT=1 \
    AIOS_WEB_TEST=http://127.0.0.1:9 AIOS_SEARCH_TEST=http://127.0.0.1:9 FAKE_SECRET_DIR="$d/home" \
    AIOS_TOKEN_FILE="$d/token" AIOS_FAKE_RAM_GB=$ram AIOS_SPEEDCHECK_AUTO=$auto FAKE_ARGS_DIR="$d/args" FAKE_REQ_LOG="$d/req.log" \
    FAKE_SPEED_FILE="$d/speed.json" AIOS_TEST_TIMEOUT_SCALE="${AIOS_TEST_TIMEOUT_SCALE:-1}" \
    AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$d/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" \
    python3 "$SRC/aiosd/aiosd.py" > "$d/aiosd.log" 2>&1 &
  local pid=$!
  for _ in $(seq 1 "$N"); do
    python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$port/api/health',timeout=2)" 2>/dev/null && break
    sleep 1
  done
  python3 "$SRC/tests/engine082_test.py" --part "$name" --base "http://127.0.0.1:$port" --src "$SRC" \
    --llama-port $((port+1)) --args-dir "$d/args" --req-log "$d/req.log" --speed-file "$d/speed.json" --home "$d/home"
  local r=$?
  # the Settings line in the desk, drawn by Qt against this service (pictures kept in $ENGINE082_OUT if set)
  python3 "$SRC/tests/engine082_test.py" --part qml --base "http://127.0.0.1:$port" --src "$SRC" --token-file "$d/token" \
    --out "${ENGINE082_OUT:-}" --label "$name" --themes "${ENGINE082_THEMES:-default,aurora}" || r=1
  if [ $r -ne 0 ]; then echo "--- last lines of the $name service log:"; tail -n 40 "$d/aiosd.log"; rc=1; fi
  kill "$pid" 2>/dev/null
  wait "$pid" 2>/dev/null
  pkill -f "fake_llama.py.*--port $((port+1))( |$)" 2>/dev/null
  pkill -f "fake_llama.py.*--port $((port+2))( |$)" 2>/dev/null
}

run_service main "$P" 16 1 '{"draft_x": 1.1, "mtp_x": "1.1,1.4,1.3"}'
run_service low $((P+10)) 6.5 0 '{}'
rm -rf "$T"
exit $rc
