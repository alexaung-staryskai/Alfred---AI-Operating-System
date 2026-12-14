#!/bin/bash
# Run the Code and git tests (tests/gitconn_test.py) against a throw-away copy of the AI service that talks to
# tests/fake_llama.py, with tests/fake_githost.py standing in for the GitHub and GitLab web APIs and bare
# repositories in a folder standing in for the git remotes. Nothing here reaches the internet or your own repositories.
#   tests/run-gitconn-test.sh            # uses the installed OS files under /opt/aios
#   AIOS_SRC=~/src/local-ai-os tests/run-gitconn-test.sh
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-7966}"
HP=$((P-1))
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-gitconn-test.XXXX)"
mkdir -p "$T/home/Downloads" "$T/home/Documents" "$T/sys" "$T/remotes"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test qwen3-embedding-0.6b-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
python3 "$SRC/tests/fake_githost.py" --port "$HP" > "$T/githost.log" 2>&1 &
hpid=$!
env -i PATH="/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" \
  AIOS_TEST_MODE=1 AIOS_GIT_TEST_URL="http://127.0.0.1:$HP" AIOS_GIT_TEST_REMOTES="$T/remotes" AIOS_OAUTH_APPS="$T/no-oauth-apps.json" \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && break; sleep 1; done
python3 "$SRC/tests/gitconn_test.py" --base http://127.0.0.1:$P --host http://127.0.0.1:$HP --home "$T/home" --remotes "$T/remotes"
rc=$?
if [ $rc -ne 0 ]; then echo "--- last lines of the service log:"; tail -n 30 "$T/aiosd.log"; fi
kill "$pid" "$hpid" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))( |$)" 2>/dev/null
wait "$pid" "$hpid" 2>/dev/null
rm -rf "$T"
exit $rc
