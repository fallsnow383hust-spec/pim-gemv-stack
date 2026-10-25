#!/usr/bin/env bash
set -euo pipefail
task_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
champ="${1:?Pass the NEW Stage 5.10 ChampSim checkout}"
deps="${2:?Pass the existing read-only vcpkg dependency prefix}"
build_root="${task_root}/artifacts/stage510"
report_dir="${task_root}/reports/stage510-baseline-repair/native"
mkdir -p "${build_root}" "${report_dir}"
run_log() {
    local name="$1"
    shift
    printf 'START %s\n' "${name}"
    if "$@" > "${report_dir}/${name}.log" 2>&1; then
        printf 'PASS %s\n' "${name}"
    else
        local result=$?
        cat "${report_dir}/${name}.log"
        printf 'FAIL %s (%s)\n' "${name}" "${result}"
        return "${result}"
    fi
}
run_log compiler c++ --version
run_log champsim_head git -C "${champ}" rev-parse HEAD
run_log core_patch_check git -C "${champ}" apply --reverse --check "${task_root}/native/champsim_stage3/core.patch"
for mode in release sanitizers; do
    if [[ "${mode}" == release ]]; then build_type=Release; sanitizer=OFF; else build_type=Debug; sanitizer=ON; fi
    run_log "native_configure_${mode}" cmake -S "${task_root}/native/champsim_stage3" \
      -B "${build_root}/native-${mode}" -DCMAKE_BUILD_TYPE="${build_type}" \
      -DCHAMPSIM_ROOT="${champ}" -DCHAMPSIM_DEPS="${deps}" -DPIM_STAGE3_SANITIZE="${sanitizer}"
    run_log "native_build_${mode}" cmake --build "${build_root}/native-${mode}" -j4
    (cd "${build_root}/native-${mode}" && run_log "native_tests_${mode}" ./pim_ooo --self-test)
    run_log "mmu_configure_${mode}" cmake -S "${task_root}/native/mmu" \
      -B "${build_root}/mmu-${mode}" -DCMAKE_BUILD_TYPE="${build_type}" \
      -DCHAMPSIM_ROOT="${champ}" -DPIM_MMU_SANITIZE="${sanitizer}"
    run_log "mmu_build_${mode}" cmake --build "${build_root}/mmu-${mode}" -j4
    run_log "mmu_tests_${mode}" "${build_root}/mmu-${mode}/mmu_tests"
    run_log "mmu_adapter_${mode}" "${build_root}/mmu-${mode}/champsim_mmu_adapter_test"
done
printf 'All native Stage 5.10 tests passed. Logs: %s\n' "${report_dir}"
