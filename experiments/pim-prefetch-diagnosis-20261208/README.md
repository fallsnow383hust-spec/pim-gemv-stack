# PIM translation prefetch diagnosis fixture

Run from the checkout root with a C++20 compiler. The experiment deliberately links only the project's timed MMU. The demand schedule, page mapping, and fixed PTE service model are synthetic. Each row runs a new model instance. The fixture never opens Qwen inputs.

```sh
exp=experiments/pim-prefetch-diagnosis-20261208
mmu=experiments/champsim-itlb-4level-20261113/source/native/mmu
headers=reports/neighborhood-speedup-20261111/source/native/mmu
cfg=configs/champsim_mmu_4level_shared_ptw_8_16.cfg
c++ -std=c++20 -O1 -I "$mmu" -I "$headers" \
  "$exp/prefetch_diagnosis.cc" "$mmu/mmu.cc" "$mmu/neighborhood.cc" \
  "$mmu/translation_prefetch.cc" -o prefetch_diagnosis
./prefetch_diagnosis "$cfg" tickets.csv > summary.csv
```

For the locally verified WASI variant, use Zig 0.14.1 and Node 24. Use a scratch directory for `tickets.csv` and preopen only the configuration and scratch directories.

```sh
zig c++ -target wasm32-wasi -std=c++20 -O1 -I "$mmu" -I "$headers" \
  "$exp/prefetch_diagnosis.cc" "$mmu/mmu.cc" "$mmu/neighborhood.cc" \
  "$mmu/translation_prefetch.cc" "$exp/wasi_exceptions.cc" -o prefetch_diagnosis.wasm
node "$exp/run_wasi.mjs" ./prefetch_diagnosis.wasm "$cfg" ./tickets.csv > summary.csv
```

The audit uses one row per semantic prediction or accepted candidate. For ATP+SBFP, the pressure and sequential training are separate fixtures. Blanks represent unobserved events. Demand timestamps are fixed MMU submission cycles, and candidates with the same-cycle issue are issued after demand. `already_demanded` includes a candidate generated in the target's demand-submission cycle. A ticket can have an eviction timestamp and a timely outcome when the retention counterfactual recovers it. `completed` in the summary counts timed MMU prefetch responses. SBFP fills drawn from returned PTE lines do not require new timed MMU requests, so issued and completed differ for ATP+SBFP.

See the [experiment record](../../docs/change-log/2026-12-08-pim-prefetch-diagnosis.md) for comparisons, checks and boundaries.
