#!/bin/bash
# Run the v0.8 boot tests (tests/boot08_test.py): the Svareon boot screen on an installed disk (bug BS-1), checked on a
# stand-in target root, and aios-bench against the stand-in model (tests/fake_llama.py), including the real
# injection-guard suite. Nothing here touches this computer's boot menu, start-up files or settings.
#   AIOS_SRC=~/src/svareon AIOS_TEST_PORT=8800 tests/run-boot08-test.sh
# Licensed under the Apache License, Version 2.0.
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-8800}"   # aios-bench's test model P+10, its hooks P+20 to P+29, a "running" model P+50, the guard suite P+60 to P+63
export AIOS_TEST_MODE=1
python3 "$SRC/tests/boot08_test.py" --src "$SRC" --port "$P" "$@"
rc=$?
# never leave a stand-in model behind
for q in $((P+10)) $((P+50)) $((P+61)); do pkill -f "fake_llama.py.*--port $q( |\$)" 2>/dev/null; done
exit $rc
