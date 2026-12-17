#!/bin/bash
# Run the v0.8.2 system tests (tests/sys082_test.py): memory warning and app order (MEM-1), the engine tied to the
# service (EN-2), the boot loader step (IS-1), whole file writes (FS-3), calendar export (CAL-1) and log caps (LOG-1).
# Starts throw-away copies of the AI service with tests/fake_llama.py. Nothing reaches the internet, and nothing
# changes this computer's boot loader, swap or journal.
#   AIOS_SRC=~/src/svareon AIOS_TEST_PORT=10810 tests/run-sys082-test.sh [--out DIR]
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-10810}"   # the service P, its engines P+1 and P+2, stand-in engines P+5 to P+7
python3 "$SRC/tests/sys082_test.py" --src "$SRC" --port "$P" "$@"
rc=$?
for q in $((P+1)) $((P+2)); do pkill -f "fake_llama.py.*--port $q( |\$)" 2>/dev/null; done
exit $rc
