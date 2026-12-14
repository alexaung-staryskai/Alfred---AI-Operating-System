#!/bin/bash
# Run the Command rules tests (tests/cmdrules_test.py) against a second, throw-away copy of the AI service that talks to
# tests/fake_llama.py instead of a real model. Nothing here touches your own tasks, memory or settings.
#   tests/run-cmdrules-test.sh            # uses the installed OS files under /opt/aios
#   AIOS_SRC=~/src/local-ai-os tests/run-cmdrules-test.sh
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-7980}"   # the service port; the stand-in model uses P+1 and P+2
# A throw-away key for this run (the real service makes its own at each start).
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-cmdrules-test.XXXX)"
mkdir -p "$T/home/Downloads" "$T/home/Documents" "$T/sys" "$T/args"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test qwen3-embedding-0.6b-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
env -i PATH=/usr/bin:/bin HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" FAKE_ARGS_DIR="$T/args" FAKE_SECRET_DIR="$T/home" \
  ${AIOS_SQLITE_VEC:+AIOS_SQLITE_VEC=$AIOS_SQLITE_VEC} \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
# Up to a minute for the service to start, longer on a slow machine (AIOS_TEST_TIMEOUT_SCALE).
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && break; sleep 1; done
python3 "$SRC/tests/cmdrules_test.py" --base http://127.0.0.1:$P --home "$T/home" --src "$SRC"
rc=$?
if [ $rc -ne 0 ]; then echo "--- last lines of the service log:"; tail -n 30 "$T/aiosd.log"; fi
kill "$pid" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))( |$)" 2>/dev/null
wait "$pid" 2>/dev/null
rm -rf "$T"
exit $rc
