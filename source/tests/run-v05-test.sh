#!/bin/bash
# Run the v0.5 tests against a throw-away copy of the AI service, the fake model (tests/fake_llama.py), a fake mail and
# calendar service (tests/fake_mailapi.py) and fake system commands (volume, brightness, clipboard, screenshot, screen).
#   AIOS_SRC=~/src/agent-os tests/run-v05-test.sh
# The test restarts the service itself (History across restarts, the action log's seal), with $T/start.sh and $T/stop.sh.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-7750}"   # the service port; the stand-in model uses P+1 and P+2, the fake mail service P+3
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-v05-test.XXXX)"
mkdir -p "$T/home/Documents" "$T/home/Downloads" "$T/sys" "$T/bin" "$T/state"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done

# ---- fake system commands; their state is kept in $T/state
S="$T/state"
echo 0.50 > "$S/volume"; echo 0 > "$S/muted"; echo 40 > "$S/bright"; printf 'nothing yet' > "$S/clip"
cat > "$T/bin/wpctl" <<EOF
#!/bin/sh
# wpctl stand-in. set-volume takes 2 seconds, so the test can see the "AI is acting" light.
case "\$1" in
  get-volume) m=""; [ "\$(cat $S/muted)" = 1 ] && m=" [MUTED]"; echo "Volume: \$(cat $S/volume)\$m";;
  set-volume) sleep 2; echo "\$3" > $S/volume;;
  set-mute) echo "\$3" > $S/muted;;
  *) exit 1;;
esac
EOF
cat > "$T/bin/brightnessctl" <<EOF
#!/bin/sh
# brightnessctl stand-in. Write "none" to $S/bright for a screen with no backlight.
b=\$(cat $S/bright)
[ "\$b" = none ] && { echo "Failed to find a suitable device." >&2; exit 1; }
case "\$*" in
  *info*) echo "intel_backlight,backlight,\$((b * 12)),\$b%,1200";;
  *set*) for a in "\$@"; do case "\$a" in *%) echo "\${a%\%}" > $S/bright;; esac; done;;
esac
EOF
cat > "$T/bin/wl-paste" <<EOF
#!/bin/sh
cat $S/clip
EOF
cat > "$T/bin/wl-copy" <<EOF
#!/bin/sh
cat > $S/clip
EOF
cat > "$T/bin/grim" <<EOF
#!/bin/sh
printf '\211PNG\r\n\032\n' > "\$1"
EOF
cat > "$T/bin/xdg-open" <<EOF
#!/bin/sh
echo "\$1" >> $S/opened
EOF
cat > "$T/bin/pcmanfm-qt" <<EOF
#!/bin/sh
echo opened >> $S/apps
sleep 5
EOF
printf '#!/bin/sh\nexec python3 %s/tests/fake_wlr_randr.py "$@"\n' "$SRC" > "$T/bin/wlr-randr"
chmod +x "$T/bin/"*

python3 "$SRC/tests/fake_mailapi.py" --port $((P+3)) --me me@example.com > "$T/mailapi.log" 2>&1 &
mpid=$!

# ---- start and stop the service (the test calls these too)
cat > "$T/start.sh" <<EOF
#!/bin/bash
env -i PATH="$T/bin:/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \\
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \\
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" \\
  AIOS_TEST_MODE=1 AIOS_CONNECTOR_TEST_URL=http://127.0.0.1:$((P+3)) AIOS_NET_TEST="$SRC/tests/fake_aios_net.py" FAKE_NET_STATE="$S/net.json" \\
  FAKE_WLR_STATE="$S/wlr.json" AIOS_DISPLAY_REVERT=3 AIOS_LAUNCH_WAIT=0.5 \\
  FAKE_SLOW_MODEL_MATCH=slow FAKE_LOAD_S=10 \\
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
"$T/start.sh"

python3 "$SRC/tests/v05_test.py" --base http://127.0.0.1:$P --home "$T/home" --src "$SRC" --tmp "$T" --mail http://127.0.0.1:$((P+3))
rc=$?
[ $rc -ne 0 ] && tail -n 60 "$T/aiosd.log"
"$T/stop.sh"
kill "$mpid" 2>/dev/null
wait 2>/dev/null
[ "${KEEP:-0}" = 1 ] && echo "kept $T" || rm -rf "$T"
exit $rc
