#!/bin/bash
# Run the v0.3 tests (queue, pause, load, cloud mode, web search, weather) against a throw-away copy of the
# AI service, the fake model (tests/fake_llama.py) a fake cloud (tests/fake_cloud.py) and a fake search/weather service (tests/fake_web.py).
#   AIOS_SRC=~/src/agent-os tests/run-v03-test.sh
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-7730}"   # the service port; the stand-in model uses P+1 and P+2
CP="${AIOS_TEST_CLOUD_PORT:-7739}"   # the fake cloud
WP="${AIOS_TEST_WEB_PORT:-7738}"     # the fake search and weather service
# A throw-away key for this run (the real service makes its own at each start).
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-v03-test.XXXX)"
mkdir -p "$T/home" "$T/sys" "$T/cloud" "$T/bin"
printf '#!/bin/sh\nexec python3 %s/tests/fake_wlr_randr.py "$@"\n' "$SRC" > "$T/bin/wlr-randr"; chmod +x "$T/bin/wlr-randr"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
python3 "$SRC/tests/fake_cloud.py" "$CP" "$T/cloud" & cpid=$!
python3 "$SRC/tests/fake_web.py" "$WP" "$T/web.log" & wpid=$!
env -i PATH="$T/bin:/usr/bin:/bin" HOME="$T/home" FAKE_WLR_STATE="$T/wlr.json" AIOS_DISPLAY_REVERT=3 AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" \
  AIOS_CLOUD_TEST_ANTHROPIC=http://127.0.0.1:$CP AIOS_CLOUD_TEST_OPENAI=http://127.0.0.1:$CP \
  AIOS_WEB_TEST=http://127.0.0.1:$WP \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
# Up to a minute for the service to start, longer on a slow machine (AIOS_TEST_TIMEOUT_SCALE).
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && break; sleep 1; done
CLOUD_PID=$cpid python3 "$SRC/tests/v03_test.py" --base http://127.0.0.1:$P --home "$T/home" --cloud-log "$T/cloud" --web-log "$T/web.log"
rc=$?
[ $rc -ne 0 ] && tail -n 40 "$T/aiosd.log"
kill "$pid" "$cpid" "$wpid" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))( |$)" 2>/dev/null
wait "$pid" 2>/dev/null
rm -rf "$T"
exit $rc
