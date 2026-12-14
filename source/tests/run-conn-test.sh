#!/bin/bash
# Run the v0.7 Connections tests (tests/conn_test.py) against a throw-away copy of the AI service that talks to
# tests/fake_llama.py, with tests/fake_mailapi.py standing in for Google's sign-in and APIs, tests/fake_thunderbird.py
# for Thunderbird with the Svareon add-on and tests/fake_bidi.py for Firefox. Nothing here reaches the internet.
#   tests/run-conn-test.sh            # uses the installed OS files under /opt/aios
#   AIOS_SRC=~/src/local-ai-os AIOS_TEST_PORT=8310 tests/run-conn-test.sh
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-8310}"
MP=$((P+5))          # fake Google APIs
CP=$((P+6))          # fake Firefox's control port
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-conn-test.XXXX)"
mkdir -p "$T/home/Downloads" "$T/home/Documents" "$T/sys" "$T/bin" "$T/home/.local/share/aios/secrets"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test qwen3-embedding-0.6b-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
# "Firefox" and "Thunderbird" on PATH are the fakes, started the way Svareon starts the real ones.
printf '#!/bin/sh\nexec python3 %s/tests/fake_bidi.py --control %s "$@"\n' "$SRC" "$CP" > "$T/bin/firefox-esr"
printf '#!/bin/sh\nexec python3 %s/tests/fake_thunderbird.py --home %s "$@"\n' "$SRC" "$T/home" > "$T/bin/thunderbird"
chmod +x "$T/bin/firefox-esr" "$T/bin/thunderbird"
# A v0.6 Google set-up, to check it moves to v0.7 on start: one key for all services, the secret in connectors.json.
cat > "$T/home/.local/share/aios/secrets/connectors.json" <<JSON
{"google": {"client_id": "old-id.apps.googleusercontent.com", "client_secret": "old-secret-77", "services": {"gmail": "read", "sheets": "read"}}}
JSON
cat > "$T/home/.local/share/aios/secrets/token-google.json" <<JSON
{"access_token": "a", "refresh_token": "r", "expires_in": 3600, "obtained": 9999999999,
 "scope": "openid email https://www.googleapis.com/auth/spreadsheets.readonly https://www.googleapis.com/auth/gmail.readonly", "account": "me@example.com"}
JSON
chmod 600 "$T/home/.local/share/aios/secrets/"*
python3 "$SRC/tests/fake_mailapi.py" --port "$MP" > "$T/mailapi.log" 2>&1 &
mpid=$!
env -i PATH="$T/bin:/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_PHONE_PORT=$((P+3)) AIOS_PHONE_BIND=127.0.0.1 AIOS_TOKEN="$TOK" \
  AIOS_TEST_MODE=1 AIOS_CONNECTOR_TEST_URL="http://127.0.0.1:$MP" AIOS_OAUTH_APPS="$T/no-oauth-apps.json" \
  AIOS_TB_ADDON="$SRC/thunderbird-addon" AIOS_LAUNCH_WAIT=1 \
  AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && break; sleep 1; done
python3 "$SRC/tests/conn_test.py" --base http://127.0.0.1:$P --api http://127.0.0.1:$MP --home "$T/home" --bin "$T/bin" \
  --src "$SRC" --bidi-control http://127.0.0.1:$CP
rc=$?
if [ $rc -ne 0 ]; then echo "--- last lines of the service log:"; tail -n 40 "$T/aiosd.log"; fi
kill "$pid" "$mpid" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))( |$)" 2>/dev/null
pkill -f "fake_bidi.py --control $CP( |$)" 2>/dev/null; pkill -f "fake_thunderbird.py --home $T/home" 2>/dev/null
wait "$pid" "$mpid" 2>/dev/null
rm -rf "$T"
exit $rc
