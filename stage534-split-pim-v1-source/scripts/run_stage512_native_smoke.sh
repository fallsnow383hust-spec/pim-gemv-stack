#!/usr/bin/env bash
# Small native-loop acceptance only: no full LLM capture or old-result mutation.
set -euo pipefail
ulimit -c 0
task_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
champ_source="${1:?Existing patched ChampSim source (read only)}"
deps="${2:?Read-only x64-linux dependency prefix}"
pin_root="${3:?Pin SDK root}"
output="${4:?New, nonexistent validation directory}"
if [[ -e "$output" ]]; then echo "Refusing existing output: $output" >&2; exit 2; fi
mkdir -p "$output"
output="$(cd "$output" && pwd)"
mkdir "$output/champsim"
for part in inc src prefetcher replacement; do cp -a "$champ_source/$part" "$output/champsim/$part"; done
cp -a "$task_root/native/mmu" "$output/champsim/pim_mmu"
(cd "$output/champsim" && find inc src prefetcher replacement pim_mmu -type f -print0 | sort -z | xargs -0 sha256sum) \
  > "$output/champsim-source.sha256"
printf 'stage512 smoke began %s\n' "$(date -Is)"
cmake -S "$task_root/integrations/pim_native" -B "$output/frontend-release" -DCMAKE_BUILD_TYPE=Release > "$output/frontend-configure.log" 2>&1
cmake --build "$output/frontend-release" -j4 > "$output/frontend-build.log" 2>&1
"$output/frontend-release/pim_native_probe" --self-test | tee "$output/helper-test.json"
objdump -d -Mintel "$output/frontend-release/pim_native_probe" > "$output/frontend-assembly.txt"
set +e
"$output/frontend-release/pim_native_probe" --kernel-test > "$output/bare-marker.log" 2>&1
bare_status=$?
set -e
if [[ "$bare_status" != 2 ]] || ! grep -q 'DBI handshake failed' "$output/bare-marker.log"; then
  echo "Bare NOP path did not fail its functional handshake" >&2; exit 2
fi
make -C "$task_root/integrations/champsim" PIN_ROOT="$pin_root" -j2 > "$output/pin-build.log" 2>&1
cpu="$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')"
taskset -c "$cpu" "$pin_root/pin" -t "$task_root/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so" \
  -o "$output/native.jsonl" -marker_output "$output/markers.jsonl" -t 1000000 -- \
  "$output/frontend-release/pim_native_probe" --kernel-test > "$output/kernel-test.log" 2>&1
cd "$task_root"
python3 -m pimstack.native_pim_trace --native-trace "$output/native.jsonl" \
  --markers "$output/markers.jsonl" --output "$output/mixed-v12.jsonl" > "$output/conversion.json"
for mode in release sanitizers; do
  if [[ "$mode" == release ]]; then type=Release; sanitize=OFF; else type=Debug; sanitize=ON; fi
  cmake -S "$task_root/native/champsim_stage3" -B "$output/native-$mode" \
    -DCMAKE_BUILD_TYPE="$type" -DCHAMPSIM_ROOT="$output/champsim" -DCHAMPSIM_DEPS="$deps" \
    -DPIM_STAGE3_SANITIZE="$sanitize" > "$output/configure-$mode.log" 2>&1
  cmake --build "$output/native-$mode" -j4 > "$output/build-$mode.log" 2>&1
  "$output/native-$mode/pim_ooo" --self-test > "$output/tests-$mode.log" 2>&1
  tail -1 "$output/tests-$mode.log"
done
cmake -S "$task_root/integrations/pim_native" -B "$output/frontend-sanitizers" \
  -DCMAKE_BUILD_TYPE=Debug -DPIM_NATIVE_SANITIZERS=ON > "$output/frontend-sanitizers-configure.log" 2>&1
cmake --build "$output/frontend-sanitizers" -j4 > "$output/frontend-sanitizers-build.log" 2>&1
"$output/frontend-sanitizers/pim_native_probe" --self-test > "$output/helper-sanitizers-test.json"
cp "$task_root/configs/stage512_native_baseline.json" "$output/native-config.json"
python3 -c 'import json,sys; x=json.load(open(sys.argv[1])); x["pim"]["memory_ordering"]="legacy_conservative"; json.dump(x,open(sys.argv[2],"w"),indent=2)' \
  "$output/native-config.json" "$output/legacy-config.json"
for mode in native legacy; do
  "$output/native-release/pim_ooo" "$output/$mode-config.json" \
    "$task_root/configs/stage510_decode_mmu.cfg" "$output/mixed-v12.jsonl" "$output/replay-$mode.json" \
    > "$output/replay-$mode.log" 2>&1
done
python3 "$task_root/scripts/check_stage512_native_replay.py" \
  --trace "$output/mixed-v12.jsonl" --markers "$output/markers.jsonl" \
  --native-replay "$output/replay-native.json" --legacy-replay "$output/replay-legacy.json" \
  --probe-stdout "$output/kernel-test.log" --native-config "$output/native-config.json" \
  --legacy-config "$output/legacy-config.json" --output "$output/results.json"
sha256sum "$output/native-release/pim_ooo" "$output/frontend-release/pim_native_probe" \
  "$task_root/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so" \
  "$task_root/configs/stage510_decode_mmu.cfg" "$output/mixed-v12.jsonl" \
  > "$output/binaries-mmu-trace.sha256"
printf 'stage512 smoke finished %s\n' "$(date -Is)"
du -sh "$output"
