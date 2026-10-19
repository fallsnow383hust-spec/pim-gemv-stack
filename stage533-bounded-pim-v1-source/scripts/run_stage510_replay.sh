#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 6 ]]; then
  echo "usage: $0 <patched-champsim> <deps-prefix> <pipeline-with-explicit-amx.json> <mmu.cfg> <mixed-v10.jsonl> <new-output-dir>" >&2
  exit 2
fi
root_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
champsim=$(realpath "$1")
deps=$(realpath "$2")
profile=$(realpath "$3")
mmu=$(realpath "$4")
trace=$(realpath "$5")
output=$(realpath -m "$6")
[[ ! -e "$output" ]] || { echo "refusing existing output directory" >&2; exit 2; }
python3 - "$profile" "$trace" <<'PY'
import gzip
import json
import sys
profile = json.load(open(sys.argv[1]))
trace_open = gzip.open if sys.argv[2].endswith(".gz") else open
with trace_open(sys.argv[2], "rt") as handle:
    header = json.loads(next(handle))
assert header["schema"] == "pim-mixed-trace-v10"
assert header["measurement_begin_event_seq"] >= 0
assert any(w["phase"] == "measured" for w in header["decode_windows"])
assert profile.get("translation_prefetch", {}).get("policy", "none") == "none", "baseline must disable prefetch"
assert not profile["pim"].get("ideal_translation", False), "not a real-translation baseline"
assert not profile["pim"].get("perfect_l1", False), "not a real-memory baseline"
assert profile["memory_hierarchy"]["enabled"] and profile["memory_hierarchy"].get("pte_shared", True)
amx = {"LDTILECFG", "STTILECFG", "TILERELEASE", "TILEZERO", "TILELOADD", "TILELOADDT1", "TILESTORED", "TDPBF16PS"}
for op in set(header["cpu_opcode_counts"]) & amx:
    timing = profile.get("amx_timing", {}).get(op)
    assert timing, f"explicit AMX timing required for {op}; no one-cycle fallback"
    assert timing["latency"] > 0 and timing["initiation_interval"] > 0 and timing["unit"]
PY
# The patched core must use the same MMU accounting version, not a stale copy.
for source in mmu.h mmu.cc translation_prefetch.cc; do
  cmp "$root_dir/native/mmu/$source" "$champsim/pim_mmu/$source"
done
mkdir -p "$output"
sha256sum "$profile" "$mmu" "$trace" > "$output/inputs.sha256"
cmake -S "$root_dir/native/champsim_stage3" -B "$output/build-release" \
  -DCMAKE_BUILD_TYPE=Release -DCHAMPSIM_ROOT="$champsim" -DCHAMPSIM_DEPS="$deps"
cmake --build "$output/build-release" -j4
ctest --test-dir "$output/build-release" --output-on-failure
"$output/build-release/pim_ooo" "$profile" "$mmu" "$trace" "$output/replay.json" > "$output/replay.stdout"
python3 - "$output/replay.json" <<'PY'
import json
import sys
s = json.load(open(sys.argv[1]))["summary"]
assert s["status"] == "passed"
assert s["measurement"]["instructions"] == s["measurement"]["retired"]
assert s["prefetch"]["issued"] == 0
print(json.dumps(s["measurement"], indent=2))
PY
