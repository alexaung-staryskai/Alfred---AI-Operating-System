#!/bin/bash
# Run the v0.8.2 route worker tests (tests/route082_test.py): the backup sorter and its card lines, the three routing
# sets, aios-scorecard (against tests/fake_llama.py), the route bar's Check answer step, aios-bench's idle memory and
# boot screen measures, the whole guard suite run from an installed layout, and Svareon commands by short name.
# A throw-away copy of the AI service answers the card-line checks. Nothing here reaches the internet.
#   AIOS_SRC=~/src/svareon AIOS_TEST_PORT=10620 tests/run-route082-test.sh [--no-guard]
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-10620}"   # the service P, its stand-in model P+1 and P+2, the scorecard's model P+30, the guard suite P+60 to P+63
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-route082-test.XXXX)"
mkdir -p "$T/home/Downloads" "$T/home/Documents" "$T/sys" "$T/guard"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test qwen3-embedding-0.6b-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
env -i PATH="/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && break; sleep 1; done
python3 "$SRC/tests/route082_test.py" --src "$SRC" --port "$P" --base "http://127.0.0.1:$P" --home "$T/home" "$@"
rc=$?
if [ $rc -ne 0 ]; then echo "--- last lines of the service log:"; tail -n 30 "$T/aiosd.log"; fi
kill "$pid" 2>/dev/null
for q in $((P+1)) $((P+30)) $((P+61)); do pkill -f "fake_llama.py.*--port $q( |\$)" 2>/dev/null; done
wait "$pid" 2>/dev/null
rm -rf "$T"
exit $rc
