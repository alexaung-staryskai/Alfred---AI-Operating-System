#!/bin/bash
# Run the v0.8 safety suite (tests/sec08_test.py): no known password and no NOPASSWD sudo, the live USB's random password,
# the first password, Always OKs in the locked store, and settings endpoints only the desk may call. It starts a throw-away
# copy of the AI service twice (the second start finds a 0.7 database and connections.json to move), with
# tests/fake_llama.py, tests/fake_guard_helper.py for the password box and the real aios-set-password in a test folder.
# Nothing writes the real /etc or /var/lib/aios-guard.
#   AIOS_SRC=~/src/local-ai-os AIOS_TEST_PORT=8100 AIOS_TEST_TIMEOUT_SCALE=3 tests/run-sec08-test.sh
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-8100}"   # the service; the stand-in model uses P+1 and P+2
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-sec08-test.XXXX)"
mkdir -p "$T/home/Downloads" "$T/home/Documents" "$T/sys" "$T/guard" "$T/run" "$T/acct/etc" "$T/acct/bin"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test qwen3-embedding-0.6b-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
# An installed computer whose account has no password yet (as aios-install leaves it), and a stand-in chpasswd.
date -u +%FT%TZ > "$T/acct/etc/aios-installed"
printf 'root:*:19000:0:99999:7:::\naios:!:19000:0:99999:7:::\n' > "$T/acct/etc/shadow"
printf '#!/bin/sh\ncat > /dev/null\nexit 0\n' > "$T/acct/bin/chpasswd"; chmod +x "$T/acct/bin/chpasswd"
start() {
  env -i PATH="/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
    AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
    AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" AIOS_TOKEN_FILE="$T/run/aios-token" \
    AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" \
    AIOS_DESK_KEY_FILE="$T/run/aios-desk-key" AIOS_ACCOUNT_TEST_DIR="$T/acct" \
    AIOS_PASSWORD_HELPER="$SRC/overlay/opt/aios/bin/aios-set-password" python3 "$SRC/aiosd/aiosd.py" >> "$T/aiosd.log" 2>&1 &
  pid=$!
  N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
  python3 - "$P" "$N" <<'PY'
import sys, time, urllib.request
port, n = sys.argv[1], int(sys.argv[2])
for _ in range(n):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2)
        break
    except Exception:
        time.sleep(1)
PY
}
stop() {
  kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
  pkill -f "fake_llama.py.*--port $((P+1))( |$)" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+2))( |$)" 2>/dev/null
}
start; stop                                              # a first start makes the database
python3 "$SRC/tests/sec08_test.py" --seed --home "$T/home" >/dev/null   # ...which then looks like a 0.7 one
start
python3 "$SRC/tests/sec08_test.py" --base http://127.0.0.1:$P --home "$T/home" --src "$SRC" --guard "$T/guard" \
  --acct "$T/acct" --desk-key "$T/run/aios-desk-key"
rc=$?
if [ $rc -ne 0 ]; then echo "--- last lines of the service log:"; tail -n 40 "$T/aiosd.log"; fi
stop
rm -rf "$T"
exit $rc
