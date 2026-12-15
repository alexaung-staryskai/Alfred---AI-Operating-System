#!/bin/bash
# Run the v0.8 Thunderbird tests (tests/mail08_test.py): first the parts that need no service (the Snap Store helper with
# fake apt and snap, the apt pins with the real apt, the Flathub check, plain failure words), then two throw-away copies
# of the AI service, one as an Intel/AMD computer (Flathub) and one as ARM64 (the Snap Store), each with fake flatpak,
# bwrap and Snap Store helper on PATH and tests/fake_thunderbird.py standing in for Thunderbird with the Svareon add-on.
# Nothing here reaches the internet, installs anything or needs root.
#   AIOS_SRC=~/src/local-ai-os AIOS_TEST_PORT=8250 tests/run-mail08-test.sh
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-8250}"
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
export AIOS_TOKEN="$TOK"
T="$(mktemp -d /tmp/aios-mail08-test.XXXX)"
mkdir -p "$T/bin" "$T/tb" "$T/fp/installed" "$T/state" "$T/sys"
for n in Qwen_Qwen3.5-4B-test Qwen3.5-0.8B-test qwen3-embedding-0.6b-test; do head -c 1000 /dev/zero > "$T/sys/$n.gguf"; done

# "Thunderbird": a script named thunderbird (so the process is called thunderbird, as the real one is) that runs the fake.
tbwrap() {  # $1 file, $2 home, $3 profile root ("" = take --root from the command line)
  cat > "$1" <<PY
#!/usr/bin/python3
import runpy, sys
args = sys.argv[1:]
if "--home" not in args:
    args = ["--home", "$2"] + args
if "$3" and "--root" not in args:
    args = ["--root", "$3"] + args
sys.argv = ["$SRC/tests/fake_thunderbird.py"] + args
runpy.run_path("$SRC/tests/fake_thunderbird.py", run_name="__main__")
PY
  chmod +x "$1"
}

# flatpak: knows the refs listed in fp/flathub.txt; fp/down makes Flathub unreachable; installs are empty files.
cat > "$T/bin/flatpak" <<PY
#!/usr/bin/python3
import os, sys
D = "$T/fp"
a = sys.argv[1:]
with open(os.path.join(D, "flatpak.log"), "a") as f:
    f.write(" ".join(a) + "\n")
with open(os.path.join(D, "path.txt"), "w") as f:     # the PATH the service gives the programs it starts
    f.write(os.environ.get("PATH", ""))
words = [x for x in a if not x.startswith("-")]
cmd = words[0] if words else ""
ref = words[-1] if len(words) > 1 else ""
down = os.path.exists(os.path.join(D, "down"))
hub = open(os.path.join(D, "flathub.txt")).read().split() if os.path.exists(os.path.join(D, "flathub.txt")) else []
inst = os.path.join(D, "installed")
if cmd == "remote-add":
    sys.exit(0)
if cmd == "remote-info":
    if down:
        print("error: Unable to load summary from remote flathub: Could not resolve hostname dl.flathub.org"); sys.exit(1)
    if ref in hub:
        print(f"Ref: app/{ref}/x86_64/stable\nVersion: 128.6.0esr"); sys.exit(0)
    print(f"error: No remote refs found for ‘{ref}’"); sys.exit(1)
if cmd == "install":
    if down:
        print("error: While pulling app/x from remote flathub: Could not resolve hostname"); sys.exit(1)
    if ref not in hub:
        print(f"error: No remote refs found for ‘{ref}’"); sys.exit(1)
    open(os.path.join(inst, ref), "w").close(); print(f"Installing {ref}... done"); sys.exit(0)
if cmd == "info":
    sys.exit(0 if os.path.exists(os.path.join(inst, ref)) else 1)
if cmd == "uninstall":
    p = os.path.join(inst, ref)
    if os.path.exists(p):
        os.remove(p); sys.exit(0)
    print(f"error: {ref} not installed"); sys.exit(1)
if cmd == "list":
    print("\n".join(sorted(os.listdir(inst)))); sys.exit(0)
if cmd == "run":
    if not os.path.exists(os.path.join(inst, ref)):
        print(f"error: app/{ref} not installed"); sys.exit(1)
    home = os.environ.get("HOME", "")
    os.execv("$T/tb/thunderbird", ["$T/tb/thunderbird", "--home", home, "--root", os.path.join(home, ".var", "app", ref, ".thunderbird")])
print("fake flatpak: unknown " + " ".join(a)); sys.exit(1)
PY
# bwrap: works unless state/bwrap-fail exists (the AppArmor userns case)
cat > "$T/bin/bwrap" <<SH
#!/bin/sh
[ -e "$T/state/bwrap-fail" ] && { echo "bwrap: setting up uid map: Permission denied" >&2; exit 1; }
exit 0
SH
# The Snap Store helper (pkexec + aios-thunderbird-snap): state/snap-rc picks its exit code (0 adds the snap)
cat > "$T/bin/fake-snap-helper" <<SH
#!/bin/bash
echo "\$*" >> "$T/state/snap-helper.log"
rc=\$(cat "$T/state/snap-rc" 2>/dev/null || echo 0)
echo "PROGRESS 5 Getting Ubuntu's package list"
echo "PROGRESS 45 Downloading Thunderbird ESR from the Snap Store (several hundred MB)"
if [ "\$rc" = 0 ]; then
  mkdir -p "$T/snapbin"; cp "$T/tb/thunderbird-snap" "$T/snapbin/thunderbird"; chmod +x "$T/snapbin/thunderbird"
  echo "DONE Thunderbird ESR is installed from the Snap Store."; exit 0
fi
[ "\$rc" = 1 ] && echo "ERROR The Snap Store didn't finish installing Thunderbird. Check the internet connection and try again."
exit "\$rc"
SH
chmod +x "$T/bin/flatpak" "$T/bin/bwrap" "$T/bin/fake-snap-helper"

rc=0
# 1. No service
python3 "$SRC/tests/mail08_test.py" --phase unit --src "$SRC" --tmp "$T/unit" --results "$T" || rc=1

# 2 and 3. The service as an Intel/AMD computer, then as ARM64
run_phase() {  # $1 arch, $2 port
  local A="$1" Q="$2" H="$T/home-$1"
  mkdir -p "$H/Documents" "$H/Downloads" "$H/.local/share/aios/secrets" "$T/proc-$A"
  rm -rf "$T/fp/installed"/* "$T/snapbin" "$T/state/snap-rc" "$T/state/search-delay"
  : > "$T/fp/flatpak.log"; : > "$T/state/snap-helper.log"
  printf 'org.mozilla.thunderbird_esr\norg.mozilla.thunderbird\norg.mozilla.Thunderbird\n' > "$T/fp/flathub.txt"
  tbwrap "$T/tb/thunderbird" "$H" ""
  tbwrap "$T/tb/thunderbird-snap" "$H" "$H/snap/thunderbird/common/.thunderbird"
  env -i PATH="$T/bin:/usr/bin:/bin" HOME="$H" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" AIOS_SYSTEM_MODELS="$T/sys" \
    AIOS_SKILLS="$SRC/skills" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" AIOS_TRUSTED_KEYS="$SRC/keys/trusted" \
    AIOS_PORT=$Q AIOS_LLAMA_PORT=$((Q+1)) AIOS_EMBED_PORT=$((Q+2)) AIOS_PHONE_PORT=$((Q+3)) AIOS_PHONE_BIND=127.0.0.1 AIOS_TOKEN="$TOK" \
    AIOS_TEST_MODE=1 AIOS_OAUTH_APPS="$T/no-oauth-apps.json" AIOS_TB_ADDON="$SRC/thunderbird-addon" AIOS_LAUNCH_WAIT=1 \
    AIOS_TB_ARCH="$A" AIOS_SNAP_BIN="$T/snapbin/thunderbird" AIOS_TB_SNAP_CMD="$T/bin/fake-snap-helper" AIOS_PROC="$T/proc-$A" \
    AIOS_MAIL_STILL_S=3 AIOS_MAIL_SEARCH_S=8 FAKE_TB_DELAY_FILE="$T/state/search-delay" \
    AIOS_PROTECTED_DIR="$T/guard-$A" AIOS_GUARD_HELPER="$SRC/tests/fake_guard_helper.py" python3 "$SRC/aiosd/aiosd.py" > "$T/aiosd-$A.log" 2>&1 &
  local pid=$!
  local N; N=$(python3 -c "import os;print(int(60*max(1.0,float(os.environ.get('AIOS_TEST_TIMEOUT_SCALE') or 1))))")
  for _ in $(seq 1 "$N"); do python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$Q/api/health',timeout=2)" 2>/dev/null && break; sleep 1; done
  python3 "$SRC/tests/mail08_test.py" --phase "$A" --src "$SRC" --base "http://127.0.0.1:$Q" --home "$H" --tmp "$T" --pid "$pid" --results "$T"
  local r=$?
  if [ $r -ne 0 ]; then echo "--- last lines of the service log ($A):"; tail -n 40 "$T/aiosd-$A.log"; rc=1; fi
  kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
  pkill -f "fake_llama.py.*--port $((Q+1))( |$)" 2>/dev/null
  pkill -f "fake_thunderbird.py --home $H" 2>/dev/null; pkill -f "$T/tb/thunderbird" 2>/dev/null; pkill -f "$T/snapbin/thunderbird" 2>/dev/null
  return 0
}
run_phase amd64 "$P"
run_phase arm64 "$((P+10))"
grep -h '^RESULT' "$T"/results-* 2>/dev/null | awk '{split($2,a,"/"); p+=a[1]; n+=a[2]} END {printf "RESULT %d/%d passed (all three parts)\n", p, n}'
rm -rf "$T"
exit $rc
