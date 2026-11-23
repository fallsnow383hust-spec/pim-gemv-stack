#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
scratch="${RUNNER_TEMP:?provide a temporary build directory}"
if [[ "$1" == mmu ]]; then
  out="$scratch/mmu-itlb"
  mkdir -p "$out"
  cp "$root"/reports/neighborhood-speedup-20261111/source/native/mmu/*.{cc,h} "$out/"
  cp "$here"/source/native/mmu/*.{cc,h} "$out/"
  cd "$out"
  opts=(-std=c++17 -O1 -DPIM_PAGE_TABLE_LEVELS=4 -I.)
  c++ "${opts[@]}" -c mmu.cc translation_prefetch.cc neighborhood.cc
  for file in "$here"/tests/itlb_mmu_test.cc "$out"/tests.cc "$out"/neighborhood_tests.cc; do
    c++ "${opts[@]}" "$file" mmu.o translation_prefetch.o neighborhood.o -o "$out/test"
    "$out/test"
  done
  c++ "${opts[@]}" "$here/tests/shared_ptw_test.cc" mmu.o translation_prefetch.o neighborhood.o -o "$out/shared_ptw_test"
  "$out/shared_ptw_test" "$root/configs/champsim_mmu_4level_shared_ptw_8_16.cfg"
elif [[ "$1" == frontend ]]; then
  sim="$scratch/build-itlb/pim_ooo"
  mkdir -p "$scratch/frontend-itlb"
  cd "$scratch/frontend-itlb"
  for suite in --layout-self-test --bounded-self-test --self-test; do "$sim" "$suite"; done
  python3 "$here/tests/frontend_gate.py" "$sim" "$root/configs/champsim_pipeline_4level_itlb.json" "$root/configs/champsim_mmu_4level_8_16.cfg" "$root/configs/champsim_mmu_4level_itlb_8_16.cfg"
else
  exit 2
fi
