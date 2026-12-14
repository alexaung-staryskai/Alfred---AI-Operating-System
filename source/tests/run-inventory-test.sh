#!/bin/bash
# Run the Apps inventory tests: first on the module itself with the records in tests/fixtures/inventory, then against a
# throw-away copy of the AI service that reads a copy of those records (AIOS_INV_ROOT) and removes apps with a fake
# helper (AIOS_APP_REMOVE) that only edits the copied dpkg status file.
#   AIOS_SRC=~/src/agent-os tests/run-inventory-test.sh
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-7950}"   # the service port; the stand-in model uses P+1 and P+2
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-inv-test.XXXX)"
FX="$SRC/tests/fixtures/inventory"
mkdir -p "$T/home/Documents" "$T/sys" "$T/bin" "$T/state"
cp -a "$FX/root" "$T/invroot"
cp -a "$FX/home/." "$T/home/"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done
S="$T/state"

# the app that Open starts (the fixture's VLC entry runs it)
cat > "$T/bin/fakeapp-vlc" <<EOF
#!/bin/sh
echo "\$*" >> $S/vlc-args
EOF
# the removal helper: logs the call and takes the package out of the copied records, like apt would
cat > "$T/bin/fake-app-remove" <<EOF
#!/bin/sh
echo "\$*" >> $S/removed
exec python3 - "\$1" "\$2" <<'PY'
import sys
kind, name = sys.argv[1], sys.argv[2]
st = "$T/invroot/var/lib/dpkg/status"
if kind == "deb":
    keep = [b for b in open(st).read().split("\n\n") if b.strip() and
            not any(ln in ("Package: " + name, "Package: " + name + "-plugin-extra") for ln in b.splitlines())]
    open(st, "w").write("\n\n".join(keep) + "\n")
print("DONE removed " + name)
PY
EOF
chmod +x "$T/bin/"*

cat > "$T/start.sh" <<EOF
#!/bin/bash
env -i PATH="$T/bin:/usr/bin:/bin" HOME="$T/home" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \\
  AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \\
  AIOS_PORT=$P AIOS_LLAMA_PORT=$((P+1)) AIOS_EMBED_PORT=$((P+2)) AIOS_TOKEN="$TOK" AIOS_LAUNCH_WAIT=0.5 \\
  AIOS_INV_ROOT="$T/invroot" AIOS_INV_HOME="$T/home" AIOS_INV_USER=alex AIOS_APP_REMOVE="$T/bin/fake-app-remove" \\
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

python3 "$SRC/tests/inventory_test.py" --base http://127.0.0.1:$P --src "$SRC" --tmp "$T"
rc=$?
[ $rc -ne 0 ] && tail -n 60 "$T/aiosd.log"
"$T/stop.sh"
wait 2>/dev/null
[ "${KEEP:-0}" = 1 ] && echo "kept $T" || rm -rf "$T"
exit $rc
