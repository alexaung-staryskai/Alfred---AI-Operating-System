#!/bin/bash
# Run the v0.7 policy tests (tests/policy_test.py) against a throw-away copy of the AI service that talks to
# tests/fake_llama.py, tests/fake_web.py and, for the password box, tests/fake_guard_helper.py.
#   AIOS_SRC=~/src/local-ai-os AIOS_TEST_PORT=8130 tests/run-policy-test.sh
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-8130}"   # the service; the stand-in model uses P+1 and P+2, the stand-in web P+3
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-policy-test.XXXX)"
mkdir -p "$T/home/Downloads" "$T/home/Documents" "$T/sys" "$T/guard"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test qwen3-embedding-0.6b-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
python3 "$SRC/tests/fake_web.py" $((P+3)) "$T/web.log" > /dev/null 2>&1 & wpid=$!
env -i PATH=/usr/bin:/bin HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" AIOS_WEB_TEST=http://127.0.0.1:$((P+3)) \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && break; sleep 1; done
python3 "$SRC/tests/policy_test.py" --base http://127.0.0.1:$P --home "$T/home" --src "$SRC" --guard "$T/guard" --weblog "$T/web.log"
rc=$?
if [ $rc -ne 0 ]; then echo "--- last lines of the service log:"; tail -n 40 "$T/aiosd.log"; fi
kill "$pid" "$wpid" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))( |$)" 2>/dev/null
wait "$pid" 2>/dev/null
rm -rf "$T"
exit $rc
