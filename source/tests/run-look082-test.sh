#!/bin/bash
# Run the v0.8.2 look tests (tests/look082_test.py): three themes (HUD removed), window frames that follow the theme,
# moving and placing windows, text contrast in every theme and the ARM64 start-up screen settings. Starts throw-away
# copies of the AI service against tests/fake_llama.py, each with a home that has the labwc settings from
# /etc/skel-aios; labwc reloads are written to a log, never sent to a real labwc. Where labwc, grim and Qt's Wayland
# plugin are installed it also runs a headless labwc with two task windows (AIOS_LOOK_RENDERS: where to keep pictures).
# Nothing here touches your own settings.
#   AIOS_SRC=~/src/svareon AIOS_TEST_PORT=11200 tests/run-look082-test.sh
#
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-11200}"   # the service port; the stand-in model uses P+1 and P+2
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-look082-test.XXXX)"
pid=""
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test; do mkdir -p "$T/sys"; head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done

start() {     # start <home dir>: the service for that home, then wait until it answers
  mkdir -p "$1/Downloads" "$1/Documents" "$1/.config/labwc" "$T/guard"
  [ -f "$1/.config/labwc/rc.xml" ] || cp "$SRC/overlay/etc/skel-aios/.config/labwc/rc.xml" "$1/.config/labwc/rc.xml"
  env -i PATH=/usr/bin:/bin HOME="$1" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
    AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
    AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" \
    AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" \
    AIOS_FRAME_THEMES="$SRC/overlay/usr/share/themes" AIOS_FRAME_RELOAD_LOG="$T/reload-$(basename "$1").log" \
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
run() { python3 "$SRC/tests/look082_test.py" --base "http://127.0.0.1:$P" --src "$SRC" "$@" | tee -a "$T/out.txt"; [ "${PIPESTATUS[0]}" -eq 0 ] || rc=1; }

echo "== a new data folder: frames follow the theme"
start "$T/home" && run --phase service --home "$T/home" --reload-log "$T/reload-home.log"; stop

echo "== a data folder saved with the HUD theme"
start "$T/old" && stop
python3 - "$T/old/.local/share/aios/aios.db" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1]); c.execute("UPDATE settings SET value='\"hud\"' WHERE key='theme'"); c.commit()
PY
start "$T/old" && run --phase hud --home "$T/old"; stop

echo "== the files"
run --phase static

echo "== a headless labwc"
run --phase labwc ${AIOS_LOOK_RENDERS:+--renders "$AIOS_LOOK_RENDERS"}

ok=$(grep -c '^PASS' "$T/out.txt"); all=$(grep -c '^\(PASS\|FAIL\)' "$T/out.txt")
echo "LOOK082 TOTAL $ok/$all passed"
if [ $rc -ne 0 ] || [ "$ok" != "$all" ]; then echo "--- last lines of the service log:"; tail -n 30 "$T/aiosd.log"; rc=1; fi
exit $rc
