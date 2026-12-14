#!/bin/bash
# Run the time zone tests: the module itself, then a throw-away copy of the AI service that reads a made-up /etc
# (AIOS_TZ_ROOT) and sets the zone with a stand-in helper (AIOS_TZ_HELPER) that only edits that made-up /etc,
# then (as root only) the real helper inside a private mount namespace. This computer's time zone is never changed.
#   AIOS_SRC=~/src/agent-os tests/run-timezone-test.sh
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-7960}"   # the service port; the stand-in model uses P+1 and P+2
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-tz-test.XXXX)"
mkdir -p "$T/home/Documents" "$T/sys" "$T/bin" "$T/state" "$T/tzroot/etc"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
S="$T/state"
: > "$S/tz-calls"
# a fresh live system: UTC
echo Etc/UTC > "$T/tzroot/etc/timezone"
ln -s /usr/share/zoneinfo/Etc/UTC "$T/tzroot/etc/localtime"

# the stand-in for /opt/aios/bin/aios-timezone: logs the call, then edits the made-up /etc like the real one would
cat > "$T/bin/fake-tz-helper" <<EOF
#!/bin/sh
echo "\$*" >> $S/tz-calls
[ -f $S/tz-fail ] && { echo "ERROR The time zone couldn't be set (test)."; exit 1; }
[ "\$1" = set ] && [ -f "/usr/share/zoneinfo/\$2" ] || { echo "ERROR That isn't a time zone name."; exit 1; }
ln -sfn "/usr/share/zoneinfo/\$2" $T/tzroot/etc/localtime
echo "\$2" > $T/tzroot/etc/timezone
echo "DONE Time zone set to \$2 (test)."
EOF
chmod +x "$T/bin/"*

cat > "$T/start.sh" <<EOF
#!/bin/bash
env -i PATH="$T/bin:/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \\
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \\
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" \\
  AIOS_TZ_ROOT="$T/tzroot" AIOS_TZ_HELPER="$T/bin/fake-tz-helper" \\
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
exit 0
EOF
chmod +x "$T/start.sh" "$T/stop.sh"
"$T/start.sh" || { echo "FAIL the service did not start"; tail -n 40 "$T/aiosd.log"; }

python3 "$SRC/tests/timezone_test.py" --base http://127.0.0.1:$P --src "$SRC" --tmp "$T"
rc=$?
[ $rc -ne 0 ] && tail -n 60 "$T/aiosd.log"
"$T/stop.sh"
wait 2>/dev/null
[ "${KEEP:-0}" = 1 ] && echo "kept $T" || rm -rf "$T"
exit $rc
