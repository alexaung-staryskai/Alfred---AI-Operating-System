#!/bin/bash
# Run the Request box and Writer tests (tests/writer_test.py) against a throw-away copy of the AI service that talks to
# tests/fake_llama.py, with stand-in app programs (they only note that they were started). Nothing here touches your
# own apps, tasks or settings.
#   tests/run-allapps-test.sh            # uses the installed OS files under /opt/aios
#   AIOS_SRC=~/src/local-ai-os tests/run-allapps-test.sh
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-7980}"
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-writer-test.XXXX)"
mkdir -p "$T/home/Downloads" "$T/home/Documents" "$T/sys" "$T/args" "$T/bin" "$T/writer"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test qwen3-embedding-0.6b-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
# stand-in programs: note the command line, stay up a few seconds like a real window would
for p in libreoffice pcmanfm-qt foot nano htop; do
  printf '#!/bin/sh\necho "%s $*" >> "%s/launch.log"\nsleep 4\n' "$p" "$T/args" > "$T/bin/$p"; chmod 755 "$T/bin/$p"
done
# flatpak: nothing is installed ("info" fails); install and remote-add only note what they were asked
printf '#!/bin/sh\necho "flatpak $*" >> "%s/launch.log"\n[ "$1" = info ] && exit 1\nexit 0\n' "$T/args" > "$T/bin/flatpak"; chmod 755 "$T/bin/flatpak"
env -i PATH="$T/bin:/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" FAKE_ARGS_DIR="$T/args" FAKE_SECRET_DIR="$T/home" \
  AIOS_LAUNCH_WAIT=0.5 AIOS_WRITER_FAKE="$T/writer" \
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd.log" 2>&1 &
pid=$!
N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && break; sleep 1; done
python3 "$SRC/tests/writer_test.py" --base http://127.0.0.1:$P --home "$T/home" --fake "$T/writer"
rc=$?
if [ $rc -ne 0 ]; then echo "--- last lines of the service log:"; tail -n 30 "$T/aiosd.log"; echo "--- launch log:"; cat "$T/args/launch.log" 2>/dev/null | tail -20; fi
kill "$pid" 2>/dev/null; pkill -f "fake_llama.py.*--port $((P+1))( |$)" 2>/dev/null
wait "$pid" 2>/dev/null
rm -rf "$T"
exit $rc
