#!/usr/bin/env bash
# Isolated build: optimize host map validation, preserve simulated behavior.
set -euo pipefail
[[ $# == 5 ]] || { echo 'usage: verify_stage513_replay_setup.sh <prior-validation-root> <deps> <native-micro-trace> <micro-profile> <new-output>'; exit 2; }
stack=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
prior=$(realpath "$1"); deps=$(realpath "$2"); micro=$(realpath "$3"); profile=$(realpath "$4")
out=$(realpath -m "$5")
[[ ! -e "$out" ]] || exit 2
mkdir "$out"
cp -a "$prior/champsim" "$out/champsim"
cp -a "$stack/native/mmu/." "$out/champsim/pim_mmu/"
for kind in release sanitizers; do
  if [[ $kind == release ]]; then build_type=Release; sanitize=OFF; else build_type=Debug; sanitize=ON; fi
  cmake -S "$stack/native/mmu" -B "$out/mmu-$kind" -DCMAKE_BUILD_TYPE="$build_type" \
    -DPIM_MMU_SANITIZE="$sanitize" > "$out/mmu-configure-$kind.log" 2>&1
  cmake --build "$out/mmu-$kind" -j 4 > "$out/mmu-build-$kind.log" 2>&1
  "$out/mmu-$kind/mmu_tests" > "$out/mmu-tests-$kind.log" 2>&1
done
cmake -S "$stack/native/champsim_stage3" -B "$out/native-release" -DCMAKE_BUILD_TYPE=Release \
  -DCHAMPSIM_ROOT="$out/champsim" -DCHAMPSIM_DEPS="$deps" > "$out/configure.log" 2>&1
cmake --build "$out/native-release" -j 4 > "$out/build.log" 2>&1
"$out/native-release/pim_ooo" --self-test > "$out/native-tests.log" 2>&1
for version in old new; do
  if [[ $version == old ]]; then binary="$prior/native-release/pim_ooo"; else binary="$out/native-release/pim_ooo"; fi
  "$binary" "$profile" "$stack/configs/stage510_decode_mmu.cfg" "$micro" "$out/micro-$version.json" \
    > "$out/micro-$version.log" 2>&1
done
python3 - "$out" <<'PY'
import json, pathlib, sys
p = pathlib.Path(sys.argv[1])
assert json.loads((p/'micro-old.json').read_text()) == json.loads((p/'micro-new.json').read_text()), 'native replay changed'
(p/'micro-equality.json').write_text(json.dumps(dict(passed=True, comparison='every native micro replay JSON field exactly equal')))
PY
python3 "$stack/scripts/run_stage511_suite.py" probe --old-binary "$prior/native-release/pim_ooo" \
  --binary "$out/native-release/pim_ooo" --profile "$stack/configs/stage510_decode_baseline.json" \
  --mmu "$stack/configs/stage510_decode_mmu.cfg" --output "$out/policy-equality" > "$out/policy-equality.log" 2>&1
sha256sum "$prior/native-release/pim_ooo" "$out/native-release/pim_ooo" "$micro" "$profile" \
  "$stack/native/mmu/mmu.cc" "$stack/native/mmu/mmu.h" > "$out/provenance.sha256"
printf 'validated\n' > "$out/status.txt"
