#!/bin/bash
# Run the v0.7 search and news tests (tests/search_test.py) against a throw-away copy of the AI service that talks to
# tests/fake_llama.py, tests/fake_search.py (Tavily, Brave Search, SearXNG, DuckDuckGo and news feeds, all on this
# computer) and, for the password box, tests/fake_guard_helper.py. No real search service is ever called.
#   AIOS_SRC=~/src/local-ai-os AIOS_TEST_PORT=8200 tests/run-search-test.sh
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-8200}"   # the service; the stand-in model uses P+1 and P+2, the stand-in search services P+3
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-search-test.XXXX)"
mkdir -p "$T/home/Downloads" "$T/home/Documents" "$T/sys" "$T/guard"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test qwen3-embedding-0.6b-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
python3 "$SRC/tests/fake_search.py" $((P+3)) > "$T/fake.log" 2>&1 & fpid=$!
env -i PATH=/usr/bin:/bin HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" \
  AIOS_WEB_TEST=http://127.0.0.1:$((P+3)) AIOS_SEARCH_TEST=http://127.0.0.1:$((P+3)) \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && break; sleep 1; done
python3 "$SRC/tests/search_test.py" --base http://127.0.0.1:$P --fake http://127.0.0.1:$((P+3)) --home "$T/home" --src "$SRC" \
  --guard "$T/guard" --log "$T/aiosd.log"
rc=$?
if [ $rc -ne 0 ]; then echo "--- last lines of the service log:"; tail -n 40 "$T/aiosd.log"; fi
kill "$pid" "$fpid" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))( |$)" 2>/dev/null
wait "$pid" 2>/dev/null
rm -rf "$T"
exit $rc
