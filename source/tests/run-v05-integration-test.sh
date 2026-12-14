#!/bin/bash
# The v0.5 integration test: the phone, Telegram, the authenticator, the voice and screen-reading add-ons, voice,
# reading the screen and the read_screen tool, all through the real service's HTTP API. It runs a throw-away copy of
# the AI service with the fake model (tests/fake_llama.py), a fake add-on helper (tests/fake_addon.py), a fake
# Telegram (tests/fake_telegram.py, started by the test), a fake recorder, whisper-cli and tesseract, and a fake grim.
#   AIOS_SRC=~/src/agent-os tests/run-v05-integration-test.sh
# Nothing here talks to Telegram or the internet.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-7780}"   # the service; the stand-in model uses P+1 and P+2, the phone page P+4, the fake Telegram P+5
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-v05i-test.XXXX)"
mkdir -p "$T/home/Documents" "$T/sys/voice" "$T/bin" "$T/state" "$T/addon" "$T/run"
chmod 700 "$T/run"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
# A speech model (a separate download from the add-on): whisper.cpp files start with "lmgg".
{ printf 'lmgg'; head -c 4000 /dev/zero; } > "$T/sys/voice/ggml-base.en.bin"

S="$T/state"
echo 0.50 > "$S/volume"; echo 0 > "$S/muted"
cat > "$T/bin/wpctl" <<EOF
#!/bin/sh
case "\$1" in
  get-volume) m=""; [ "\$(cat $S/muted)" = 1 ] && m=" [MUTED]"; echo "Volume: \$(cat $S/volume)\$m";;
  set-volume) echo "\$3" > $S/volume;;
  set-mute) echo "\$3" > $S/muted;;
  *) exit 1;;
esac
EOF
cat > "$T/bin/grim" <<EOF
#!/bin/sh
for a in "\$@"; do last="\$a"; done
printf '\211PNG\r\n\032\n' > "\$last"
echo "\$*" >> $S/grim.log
EOF
chmod +x "$T/bin/"*
ln -s "$SRC/tests/fake_recorder.py" "$T/bin/pw-record"
# The add-on helper's state: what "install" copies where (the fake whisper-cli and tesseract).
cat > "$S/addon.json" <<EOF
{"installed": {}, "delay": 0.15,
 "files": {"voice": [["$SRC/tests/fake_whisper.py", "$T/addon/whisper-cli"]],
           "ocr": [["$SRC/tests/fake_tesseract.py", "$T/addon/tesseract"]]}}
EOF

cat > "$T/start.sh" <<EOF
#!/bin/bash
env -i PATH="$T/bin:/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \\
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \\
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" \\
  AIOS_PHONE_PORT=$((P+4)) AIOS_PHONE_BIND=127.0.0.1 AIOS_TELEGRAM_API=http://127.0.0.1:$((P+5)) \\
  AIOS_ADDON_CMD="python3 $SRC/tests/fake_addon.py" FAKE_ADDON_STATE="$S/addon.json" \\
  AIOS_WHISPER_BIN="$T/addon/whisper-cli" AIOS_TESSERACT_BIN="$T/addon/tesseract" \\
  FAKE_WHISPER_TEXT="Remind me to water the plants" WAYLAND_DISPLAY=wayland-test XDG_RUNTIME_DIR="$T/run" \\
  AIOS_TEST_MODE=1 AIOS_PROTECTED_DIR="$T/guard" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" >> "$T/aiosd.log" 2>&1 &
echo \$! > "$T/aiosd.pid"
N=\$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
for _ in \$(seq 1 "\$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$P/api/health',timeout=2)" 2>/dev/null && exit 0; sleep 1; done
exit 1
EOF
cat > "$T/stop.sh" <<EOF
#!/bin/bash
pid=\$(cat "$T/aiosd.pid" 2>/dev/null)
[ -n "\$pid" ] && kill "\$pid" 2>/dev/null
for _ in \$(seq 1 50); do kill -0 "\$pid" 2>/dev/null || break; sleep 0.2; done
pkill -f "fake_llama.py.*--port $((P+1))( |\$)" 2>/dev/null
pkill -f "fake_llama.py.*--port $((P+2))( |\$)" 2>/dev/null
sleep 0.5
exit 0
EOF
chmod +x "$T/start.sh" "$T/stop.sh"
if ! "$T/start.sh"; then
  echo "FAIL the service didn't start"; tail -n 60 "$T/aiosd.log"; "$T/stop.sh"; rm -rf "$T"; exit 1
fi

python3 "$SRC/tests/v05_integration_test.py" --base http://127.0.0.1:$P --phone http://127.0.0.1:$((P+4)) \
  --telegram-port $((P+5)) --home "$T/home" --src "$SRC" --tmp "$T"
rc=$?
[ $rc -ne 0 ] && tail -n 80 "$T/aiosd.log"
"$T/stop.sh"
wait 2>/dev/null
[ "${KEEP:-0}" = 1 ] && echo "kept $T" || rm -rf "$T"
exit $rc
