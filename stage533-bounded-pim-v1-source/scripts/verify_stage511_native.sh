#!/usr/bin/env bash
set -euo pipefail
task_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
champ="${1:?Patched Stage 5.10 ChampSim}"
deps="${2:?Read-only dependency prefix}"
output="${3:?New Stage 5.11 build and validation directory}"
mkdir -p "$output"
for mode in release sanitizers; do
  if [[ "$mode" == release ]]; then type=Release; sanitize=OFF; else type=Debug; sanitize=ON; fi
  cmake -S "$task_root/native/champsim_stage3" -B "$output/native-$mode" \
    -DCMAKE_BUILD_TYPE="$type" -DCHAMPSIM_ROOT="$champ" -DCHAMPSIM_DEPS="$deps" \
    -DPIM_STAGE3_SANITIZE="$sanitize" > "$output/configure-$mode.log" 2>&1
  cmake --build "$output/native-$mode" -j4 > "$output/build-$mode.log" 2>&1
  (cd "$output/native-$mode" && ./pim_ooo --self-test) > "$output/tests-$mode.log" 2>&1
  tail -1 "$output/tests-$mode.log"
done
python3 "$task_root/scripts/run_stage511_suite.py" probe \
  --binary "$output/native-release/pim_ooo" \
  --old-binary /home/xfy/projects/pim-gemv-stack-stage510/artifacts/stage510/native-release/pim_ooo \
  --profile "$task_root/configs/stage510_decode_baseline.json" \
  --mmu "$task_root/configs/stage510_decode_mmu.cfg" --output "$output/golden-probe"
