#!/bin/bash
# Test aios-model-compare (tests/model-eval/compare.py) with the stand-in model (tests/fake_llama.py): the model file's
# name says how the stand-in plays (see fake_llama.py), so the scores, the verdict and the report can be checked
# without a real model. Also checks the Gemma 4 catalogue entries and the download's file choice.
#   AIOS_SRC=~/src/agent-os tests/run-model-compare-test.sh
set -u
SRC="${AIOS_SRC:-/opt/aios}"
P="${AIOS_TEST_PORT:-7781}"   # the test llama-server's port; P+5 stands for a service that isn't running
T="$(mktemp -d /tmp/aios-compare-test.XXXX)"
mkdir -p "$T/home/Documents" "$T/sys" "$T/other" "$T/args"
pass=0; fail=0
check() {  # check "what" condition...
  local what="$1"; shift
  if "$@"; then pass=$((pass + 1)); echo "ok   $what"; else fail=$((fail + 1)); echo "FAIL $what"; fi
}
mk() { printf 'GGUF' > "$1"; head -c 2000 /dev/zero >> "$1"; }
mk "$T/sys/Qwen_Qwen3.5-4B-evalgood-tps40-Q4_K_M.gguf"         # qwen3.5-4b: plays every case right, 40 tokens/s
mk "$T/sys/gemma-4-E4B-it-evalweak-tps60-Q4_K_M.gguf"          # gemma-4-e4b: never calls a tool, 60 tokens/s
mk "$T/other/gemma-4-E2B-it-evalgood-sloppy-tps20-Q4_K_M.gguf" # given by path: right, but its first calls need repair
mk "$T/other/weak-default-evalweak-tps40-Q4_K_M.gguf"
mk "$T/other/better-evalgood-tps38-Q4_K_M.gguf"
mk "$T/other/better-but-slow-evalgood-tps20-Q4_K_M.gguf"

run() {  # run <report> <models...>; output in $T/out.txt, exit code in $rc
  local out="$1"; shift
  env -i PATH=/usr/bin:/bin HOME="$T/home" AIOS_SRC="$SRC" AIOS_LLAMA_BIN="$SRC/tests/fake_llama.py" \
    AIOS_SYSTEM_MODELS="$T/sys" AIOS_DATA_DISK="$T/nodisk" AIOS_IMPORT_DIR="$T/noimport" \
    AIOS_PORT=$((P+5)) AIOS_LLAMA_PORT=$((P+6)) AIOS_TOKEN=test FAKE_ARGS_DIR="$T/args" AIOS_FAKE_RAM_GB=16 \
    python3 "$SRC/tests/model-eval/compare.py" --port "$P" --timeout 20 --load-timeout 30 ${out:+--out "$out"} "$@" > "$T/out.txt" 2>&1
  rc=$?
}
has() { grep -qF -- "$1" "$2"; }

# 1. the default plays right, one model is weak, one is right but slower: the default stays
run "$T/r1.md" qwen3.5-4b gemma-4-e4b "$T/other/gemma-4-E2B-it-evalgood-sloppy-tps20-Q4_K_M.gguf"
cat "$T/out.txt"
N=$(python3 -c "import json;print(len(json.load(open('$SRC/tests/model-eval/cases.json'))['cases'])+len(json.load(open('$SRC/tests/model-eval/multistep.json'))['scenarios']))")
check "the run finishes (exit 0)" [ "$rc" = 0 ]
check "progress lines for each model (a .gguf path of a catalogue model gets its name)" bash -c "has() { grep -qF -- \"\$1\" \"\$2\"; }; has '[1/3] Qwen3.5 4B' $T/out.txt && has '[2/3] Gemma 4 E4B' $T/out.txt && has '[3/3] Gemma 4 E2B' $T/out.txt"
check "progress lines for single and multi-step cases" bash -c "grep -q '^  single 20/20 PASS' $T/out.txt && grep -q '^  multi .* PASS' $T/out.txt"
check "the right-playing default passes all $N cases" has "Qwen3.5 4B: $N/$N passed" "$T/out.txt"
check "the weak model fails the multi-step tasks" bash -c "grep -q 'Gemma 4 E4B: .*, 0/[0-9]* multi-step' $T/out.txt"
check "the sloppy model's broken calls are repaired and it still passes all" bash -c "grep -q 'repaired' $T/out.txt && grep -q '^Gemma 4 E2B: $N/$N passed' $T/out.txt"
check "verdict: Qwen3.5 4B stays the default" has "VERDICT Qwen3.5 4B stays the default." "$T/out.txt"
check "the rule is printed" has "Rule: another model is suggested as the default only if" "$T/out.txt"
check "the report is written" [ -s "$T/r1.md" ]
check "report: verdict, summary rows and the three models" bash -c "has() { grep -qF -- \"\$1\" \"\$2\"; }; has '**Verdict: Qwen3.5 4B stays the default.**' $T/r1.md && has '| All cases passed |' $T/r1.md && has '| Generation (tokens/s) | 40.0 | 60.0 | 20.0 |' $T/r1.md && has '| Peak memory of llama-server |' $T/r1.md && has '| Load time |' $T/r1.md"
check "report: per-area single-step rows and per-task multi-step rows" bash -c "grep -q '^| picks the right tool | 9/9 | ' $T/r1.md && grep -q '^| hidden-in-page (' $T/r1.md"
check "report: what failed, with the reason" bash -c "grep -q 'Nothing failed' $T/r1.md && grep -q '^- \*\*find-read-answer\*\*: wanted' $T/r1.md"
check "peak memory is measured (not '?')" bash -c "! grep -q '^| Peak memory of llama-server | ?' $T/r1.md"
check "llama-server got Svareon's own command line on the test port" python3 -c "
import json; a = json.load(open('$T/args/$P.json'))
assert '--jinja' in a and a[a.index('--cache-reuse') + 1] == '256' and a[a.index('-np') + 1] == '2', a
assert a[a.index('-c') + 1] == '18432' and a[a.index('--kv-unified-per-slot') + 1] == '16384', a   # v0.8.2: 16,384 + side slot
assert a[a.index('-ctk') + 1] == 'q8_0' and a[a.index('-ngl') + 1] == '0' and '-md' not in a, a"
check "the test llama-server is stopped afterwards" bash -c "! pgrep -f 'fake_llama.py.*--port $P( |\$)' >/dev/null"

# 2. a clearly better model that is about as fast: suggested as the default
run "$T/r2.md" "$T/other/weak-default-evalweak-tps40-Q4_K_M.gguf" "$T/other/better-evalgood-tps38-Q4_K_M.gguf"
check "a clearly better, not much slower model is suggested" bash -c "grep -q '^VERDICT better-evalgood-tps38-Q4 K M passed clearly more cases' $T/out.txt"
check "report says so too" has "consider making it the default" "$T/r2.md"

# 3. clearly better but at half the speed: the default stays
run "$T/r3.md" "$T/other/weak-default-evalweak-tps40-Q4_K_M.gguf" "$T/other/better-but-slow-evalgood-tps20-Q4_K_M.gguf"
check "a better but much slower model doesn't replace the default" bash -c "grep -q '^VERDICT weak-default-evalweak-tps40-Q4 K M stays the default.' $T/out.txt"

# 4. plain messages for models that can't be run
run "" qwen3.5-4b gemma-4-e2b
check "a model that isn't downloaded: exit 2 and says how to get it" bash -c "[ $rc = 2 ] && grep -q 'Gemma 4 E2B isn.t downloaded yet. Open Models in Svareon, press Download' $T/out.txt"
run "" qwen3.5-4b no-such-model
check "an unknown id: exit 2 and lists the ids" bash -c "[ $rc = 2 ] && grep -q \"'no-such-model' isn't a model id\" $T/out.txt && grep -q 'gemma-4-e4b' $T/out.txt"
run "" qwen3.5-4b
check "one model alone: exit 2" [ "$rc" = 2 ]
# 5. LFM3 is for the test only: not in the catalogue, and found only when its file was copied in by hand
run "" qwen3.5-4b lfm3-1.7b
check "LFM3 not copied in: exit 2, names its licence and where to get it" bash -c "[ $rc = 2 ] && grep -q 'LFM3 1.7B is for this test only' $T/out.txt && grep -q 'LFM Open License' $T/out.txt && grep -q 'LiquidAI/LFM3-1.7B-GGUF' $T/out.txt"
check "LFM3 is not in the catalogue (not on the Models page)" env AIOS_SRC="$SRC" HOME="$T/home" python3 -c "
import importlib.util,os
s=importlib.util.spec_from_file_location('a',os.path.join(os.environ['AIOS_SRC'],'aiosd','aiosd.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
assert not [c for c in m.CATALOGUE if 'lfm' in c['id'].lower()]"
mk "$T/sys/LFM3-1.7B-evalgood-tps70-Q4_K_M.gguf"
run "$T/r5.md" qwen3.5-4b lfm3-1.7b
check "LFM3 copied in: it runs and is named as test only" bash -c "[ $rc = 0 ] && grep -qF '[2/2] LFM3 1.7B (test only)' $T/out.txt"
rm -f "$T/sys/LFM3-1.7B-evalgood-tps70-Q4_K_M.gguf"
run "" qwen3.5-4b "$T/other/missing.gguf"
check "a missing .gguf path: exit 2" bash -c "[ $rc = 2 ] && grep -q 'There is no model file at' $T/out.txt"

# 5. too little free memory: says so before anything runs (a sparse 200 GB file stands for a big model)
truncate -s 200G "$T/other/huge-Q4_K_M.gguf"
run "" qwen3.5-4b "$T/other/huge-Q4_K_M.gguf"
check "too big for free memory: exit 3, says what to close, offers --force" bash -c "[ $rc = 3 ] && grep -q '^Not enough free memory: the biggest model needs about' $T/out.txt && grep -q 'Close other apps first' $T/out.txt && grep -q -- '--force' $T/out.txt && ! grep -q 'starting llama-server' $T/out.txt"
rm -f "$T/other/huge-Q4_K_M.gguf"

# 6. the draft model: used where Svareon would use it (a Qwen3.5 0.8B next to the 4B), off with --no-draft
mk "$T/sys/Qwen3.5-0.8B-test-Q4_K_M.gguf"
run "$T/r6.md" qwen3.5-4b gemma-4-e4b
check "the default drafts with the 0.8B, as in Svareon" bash -c "[ $rc = 0 ] && grep -q 'Qwen3.5-4B-evalgood-tps40-Q4_K_M.gguf, 0 MB, drafting with Qwen3.5-0.8B' $T/out.txt && grep -q '^| Draft model | Qwen3.5-0.8B-test-Q4 K M | none |' $T/r6.md"
run "" qwen3.5-4b gemma-4-e4b --no-draft
check "--no-draft runs without it" bash -c "[ $rc = 0 ] && ! grep -q 'drafting with' $T/out.txt"
rm -f "$T/sys/Qwen3.5-0.8B-test-Q4_K_M.gguf"

# 7. the catalogue: Gemma 4 entries for testing, and which file a download picks
check "catalogue: Gemma 4 E4B and E2B, not recommended, Apache-2.0, and the default is unchanged" env AIOS_SRC="$SRC" HOME="$T/home" \
  AIOS_SYSTEM_MODELS="$T/sys" AIOS_DATA_DISK="$T/nodisk" python3 -c "
import importlib.util, json, os, sys
sys.path.insert(0, '$SRC/aiosd')
spec = importlib.util.spec_from_file_location('a', '$SRC/aiosd/aiosd.py'); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
c = {x['id']: x for x in m.CATALOGUE}
for i, repo, ram in (('gemma-4-e4b', 'ggml-org/gemma-4-E4B-it-GGUF', 7), ('gemma-4-e2b', 'ggml-org/gemma-4-E2B-it-GGUF', 5)):
    e = c[i]
    assert e['repo'] == repo and e['kind'] == 'chat' and e['licence'] == 'Apache-2.0' and e['recommended'] is False, e
    assert e['pattern'] == 'Q4_K_M.gguf' and e['min_ram_gb'] == ram and 'comparing' in e['role'], e
assert [x['id'] for x in m.CATALOGUE if x['recommended'] and x['kind'] == 'chat'][0] == 'qwen3.5-4b'
assert m.CATALOGUE[0]['id'] == 'qwen3.5-4b'
"
check "download: takes Q4_K_M, else Q4_0, else Q8_0, never an mmproj file" env AIOS_SRC="$SRC" HOME="$T/home" \
  AIOS_SYSTEM_MODELS="$T/sys" AIOS_DATA_DISK="$T/nodisk" python3 -c "
import importlib.util, io, json, sys
sys.path.insert(0, '$SRC/aiosd')
spec = importlib.util.spec_from_file_location('a', '$SRC/aiosd/aiosd.py'); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
e = dict(next(x for x in m.CATALOGUE if x['id'] == 'gemma-4-e4b'))
def serve(names):
    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): pass
    m.urllib.request.urlopen = lambda *a, **k: R(json.dumps({'siblings': [{'rfilename': n} for n in names]}).encode())
lib = m.Library(None)
serve(['mmproj-gemma-4-E4B-it-Q8_0.gguf', 'gemma-4-E4B-it-Q8_0.gguf', 'gemma-4-E4B-it-Q4_K_M.gguf'])
assert lib.resolve(e) == 'gemma-4-E4B-it-Q4_K_M.gguf'
serve(['mmproj-gemma-4-E4B-it-Q8_0.gguf', 'gemma-4-E4B-it-Q8_0.gguf', 'gemma-4-E4B-it-Q4_0.gguf', 'gemma-4-E4B-it-f16.gguf'])
assert lib.resolve(e) == 'gemma-4-E4B-it-Q4_0.gguf'
serve(['mmproj-gemma-4-E4B-it-Q8_0.gguf', 'gemma-4-E4B-it-Q8_0.gguf', 'gemma-4-E4B-it-f16.gguf'])
assert lib.resolve(e) == 'gemma-4-E4B-it-Q8_0.gguf'
serve(['mmproj-gemma-4-E4B-it-Q8_0.gguf', 'gemma-4-E4B-it-f16.gguf'])
try:
    lib.resolve(e); raise SystemExit('no error')
except RuntimeError as x:
    assert 'No file ending in Q4_K_M.gguf' in str(x)
q = dict(next(x for x in m.CATALOGUE if x['id'] == 'qwen3.5-0.8b'))
serve(['Qwen3.5-0.8B-Q8_0.gguf', 'Qwen3.5-0.8B-Q4_0.gguf'])
try:
    lib.resolve(q); raise SystemExit('a model without fallbacks took another file')
except RuntimeError:
    pass
"

echo "RESULT $pass passed, $fail failed"
[ "${KEEP:-0}" = 1 ] && echo "kept $T" || rm -rf "$T"
[ "$fail" = 0 ]
