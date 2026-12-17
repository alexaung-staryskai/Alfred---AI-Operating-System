#!/bin/bash
# Run the v0.8.2 "smarter AI" tests (tests/ai082_test.py): the tools sent for each kind of ask (A2) and how a needed
# tool comes back (A2b), follow-ups sorted again (#93), the context budget that counts everything (#92), a too-long
# prompt told apart from "no tools" (#91), the calculator (A7), the prompt notes and examples (A8) and an identical
# empty call that isn't repeated (#108). A throw-away copy of the AI service talks to tests/fake_llama.py, which logs
# every request it gets ($FAKE_REQ_LOG). Nothing here reaches the internet or touches your own files.
#   AIOS_SRC=~/src/local-ai-os AIOS_TEST_PORT=10400 tests/run-ai082-test.sh
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-10400}"   # the service; the stand-in model uses P+1 and P+2
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-ai082-test.XXXX)"
mkdir -p "$T/home/Documents" "$T/home/Empty" "$T/sys" "$T/guard" "$T/bin"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
# Four notes of about 5,900 characters each: read one after the other they don't fit an 8,192-token memory whole.
for i in 1 2 3 4; do
  python3 -c "import sys;print((('note '+sys.argv[1]+': the quarterly figures and the plan for the next quarter. ') * 120)[:5900])" "$i" \
    > "$T/home/Documents/note$i.txt"
done
env -i PATH="$T/bin:/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" FAKE_REQ_LOG="$T/requests.jsonl" \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" \
  python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in $(seq 1 "$N"); do
  python3 -c "import sys,urllib.request;urllib.request.urlopen(sys.argv[1],timeout=2)" "http://127.0.0.1:$P/api/health" 2>/dev/null && break
  sleep 1
done
python3 "$SRC/tests/ai082_test.py" --base "http://127.0.0.1:$P" --src "$SRC" --home "$T/home" --log "$T/requests.jsonl"
rc=$?
if [ $rc -ne 0 ]; then echo "--- last lines of the service log:"; tail -n 40 "$T/aiosd.log"; fi
kill "$pid" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))( |$)" 2>/dev/null
wait "$pid" 2>/dev/null
rm -rf "$T"
exit $rc
